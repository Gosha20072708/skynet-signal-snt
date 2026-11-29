"""Learning features: source integrity, cohorts, review versions, and retrieval."""
import json
from datetime import date
from pathlib import Path

import pytest

from core.coaching import CoachingSession, load_sessions, monitor_session, save_session
from core.comparison import (PairExplanation, build_comparison_prompt, explain_pair,
                             find_pairs, profile_visit, validate_explanation)
from core.decisions import analysis_fingerprint, delete_decision, load_decisions, save_decision
from core.models import Shift, Visit, VisitAnalysis
from core.results import load_result, result_path, save_result
from llm.client import AIStudioError


def visit(vid="v", text="Хочу подключить интернет на дачу. Сколько стоит роутер? Только летом.", manager="Анна"):
    return Visit(visit_id=vid, shift_id="s", manager=manager, turns=[
        {"idx": 0, "speaker": "visitor", "text": text},
        {"idx": 2, "speaker": "manager", "text": "Уточню условия подключения и отдельно назову платежи."},
        {"idx": 5, "speaker": "visitor", "text": "Спасибо."},
    ])


def analysis(vid="v", status="missed", outcome="thinking"):
    return VisitAnalysis(visit_id=vid, outcome={"label": outcome, "evidence": [5]}, checklist=[
        {"step_id": "cost_clarity", "status": status,
         "evidence": [2] if status in {"done", "partial"} else []},
    ])


def shift(day, v):
    return Shift(shift_id=v.visit_id, date=day, village="СНТ А", visits=[v])


def session(**kwargs):
    return CoachingSession("event", "Платежи", "cost_clarity", date(2026, 6, 11), 2, **kwargs)


def test_instruction_boundaries_no_overlap():
    shifts = [shift(f"2026-06-{day:02d}", visit(str(day))) for day in (8, 9, 10, 11, 12, 13)]
    analyses = [analysis(str(day)) for day in (8, 9, 10, 11, 12, 13)]
    r = monitor_session(session(), shifts, analyses)
    assert [x["visit_id"] for x in r.before.rows] == ["9", "10"]
    assert [x["visit_id"] for x in r.after.rows] == ["11", "12"]


def test_missing_after_is_not_zero_percent_or_improvement():
    r = monitor_session(session(), [shift("2026-06-10", visit())], [analysis()])
    assert r.before.model_gap_rate == 100
    assert r.after.model_gap_rate is None
    assert r.after.reviewed_gap_rate is None
    assert any("пока нет" in s for s in r.messages)


@pytest.mark.parametrize("status,denominator,gap", [("done", 1, 0), ("partial", 1, 100),
    ("missed", 1, 100), ("unknown", 0, None), ("not_applicable", 0, None)])
def test_cohort_denominators(status, denominator, gap):
    r = monitor_session(session(), [shift("2026-06-10", visit())], [analysis(status=status)])
    assert r.before.assessed == denominator
    assert r.before.model_gap_rate == gap


def test_dismissed_is_not_success_and_unreviewed_is_not_confirmed():
    shifts = [shift("2026-06-10", visit(x)) for x in ("a", "b", "c", "d")]
    analyses = [analysis("a"), analysis("b", "done"), analysis("c"), analysis("d")]
    r = monitor_session(session(), shifts, analyses, reviews={
        ("a", "cost_clarity"): "confirmed", ("b", "cost_clarity"): "confirmed",
        ("c", "cost_clarity"): "dismissed"})
    assert r.before.assessed == 4 and r.before.confirmed == 2
    assert r.before.dismissed == 1
    assert r.before.reviewed_gap_rate == 50
    assert r.before.review_coverage == 75
    assert r.before.model_gap_rate == 75


def test_manager_village_and_missing_data_filters():
    shifts = [shift("2026-06-10", visit("a")), shift("2026-06-11", visit("b", manager="Борис")),
              shift(None, visit("c")), shift("2026-06-11", visit("d"))]
    r = monitor_session(session(manager="Анна"), shifts, [analysis("a"), analysis("b")])
    assert r.before.total == 1 and r.after.total == 0
    assert r.no_date == 1 and r.missing_analysis == 1
    assert monitor_session(session(villages=("СНТ Б",)), shifts, []).missing_analysis == 0


@pytest.mark.parametrize("outcome", ["no_business", "not_a_visit"])
def test_nonbusiness_excluded_from_sales_skill(outcome):
    r = monitor_session(session(), [shift("2026-06-10", visit())], [analysis(outcome=outcome)])
    assert r.before.total == 0


def test_duplicate_observations_rejected():
    with pytest.raises(ValueError):
        monitor_session(session(), [shift("2026-06-10", visit())] * 2, [analysis()])


def test_coaching_event_persists(tmp_path):
    db = tmp_path / "events.sqlite"
    saved = save_session(title=" Три платежа ", step_id="cost_clarity", instruction_date=date(2026, 6, 11),
                         manager="Анна", villages=["СНТ А"], path=db)
    assert load_sessions(db) == [saved]
    with pytest.raises(ValueError):
        save_session(title="", step_id="cost_clarity", instruction_date=date.today(), path=db)


def test_versioned_reviews_do_not_reuse_legacy_or_changed_sources(tmp_path):
    db = tmp_path / "review.sqlite"
    v, a = visit(), analysis()
    fingerprint = analysis_fingerprint(v, a)
    save_decision("v", "cost_clarity", "dismissed", path=db)
    assert load_decisions(path=db, fingerprints={"v": fingerprint}) == {}
    save_decision("v", "cost_clarity", "confirmed", path=db, fingerprint=fingerprint)
    assert load_decisions(path=db, fingerprints={"v": fingerprint}) == {("v", "cost_clarity"): "confirmed"}
    changed = v.model_copy(deep=True); changed.turns[0].text += " Другие условия."
    assert load_decisions(path=db, fingerprints={"v": analysis_fingerprint(changed, a)}) == {}
    changed_analysis = a.model_copy(deep=True); changed_analysis.checklist[0].status = "unknown"
    assert analysis_fingerprint(v, changed_analysis) != fingerprint
    delete_decision("v", "cost_clarity", path=db, fingerprint=fingerprint)
    assert load_decisions(path=db, fingerprints={"v": fingerprint}) == {}


def test_new_connection_seasonality_not_misclassified_as_billing():
    assert profile_visit(visit(text="Хочу провести интернет на дачу. За зиму платить не хочу.")).intent == "connection"


def test_pairs_use_visitors_not_manager_pitch_and_need_contrasting_outcomes():
    a, b = visit("a"), visit("b")
    aa, ab = analysis("a", outcome="application"), analysis("b")
    pairs = find_pairs([a, b], [aa, ab])
    assert len(pairs) == 1
    b.turns[1].text = "Совсем другой текст менеджера про кино и погоду."
    assert find_pairs([a, b], [aa, ab])[0].similarity == pairs[0].similarity
    assert find_pairs([a, b], [aa, analysis("b", outcome="application")]) == []
    assert find_pairs([a, b], [aa, analysis("b", outcome="promised_callback")]) == []


def test_pairs_exclude_incompatible_regions_and_living_modes():
    a, b = visit("a"), visit("b")
    analyses = [analysis("a", outcome="application"), analysis("b")]
    assert find_pairs([a, b], analyses, coverage_by_visit={"a": "vyborgsky", "b": "full"}) == []
    b.turns[0].text = "Хочу подключить интернет в дом. Сколько стоит роутер? Живём круглый год."
    assert find_pairs([a, b], analyses) == []


def test_pairs_do_not_mix_support_and_new_connection():
    a = visit("a", text="Подключили интернет. Не работает роутер, сколько стоит мастер?")
    b = visit("b")
    assert find_pairs([a, b], [analysis("a", outcome="ticket"), analysis("b")]) == []


def test_transfer_and_new_connection_have_different_conditions():
    a = visit("a", text="Дом купил, прошлые хозяева подключены были. Можно на меня перевести?")
    assert profile_visit(a).intent == "transfer"
    assert find_pairs([a, visit("b")], [analysis("a", outcome="application"), analysis("b")]) == []


def test_no_fabricated_pairs_for_greetings_or_duplicates():
    a, b = visit("a", text="Здравствуйте. Спасибо."), visit("b", text="Добрый день. Спасибо.")
    assert find_pairs([a, b], [analysis("a", outcome="application"), analysis("b")]) == []
    with pytest.raises(ValueError):
        find_pairs([a, a], [analysis("a")])


def test_sparse_evidence_validation_and_model_repair():
    good = {"comparable": True, "summary": "Похожий запрос; исходы различаются.", "observations": [
        {"text": "Разные ответы на вопрос о стоимости.", "first_evidence": [2], "second_evidence": [0, 2]}]}
    bad = json.loads(json.dumps(good)); bad['observations'][0]['first_evidence'] = [1]
    assert validate_explanation(PairExplanation.model_validate(bad), visit("a"), visit("b"))
    class Client:
        count = 0
        def complete_json(self, *args, **kwargs):
            self.count += 1
            return bad if self.count == 1 else good
    client = Client()
    result = explain_pair(visit("a"), visit("b"), analysis("a"), analysis("b"), client=client)
    assert client.count == 2 and result.comparable
    class BadClient:
        def complete_json(self, *args, **kwargs): return bad
    with pytest.raises(AIStudioError):
        explain_pair(visit("a"), visit("b"), analysis("a"), analysis("b"), client=BadClient())


def test_comparison_rejects_wrong_visit_links():
    with pytest.raises(ValueError):
        build_comparison_prompt(visit("a"), visit("b"), analysis("wrong"), analysis("b"))


SCRIPT = {"stages": [{"id": "cost_clarity"}]}
CATALOG = {"tariff": 100}


def test_saved_results_validate_content_context_and_contract(tmp_path):
    s, aa = shift("2026-06-10", visit()), [analysis()]
    kwargs = dict(directory=tmp_path, script=SCRIPT, catalog=CATALOG)
    save_result(s, aa, **kwargs)
    assert json.loads(result_path(s.shift_id, tmp_path).read_text(encoding="utf-8"))["summary"]["total_visits"] == 1
    assert load_result(s, **kwargs) == aa
    changed = s.model_copy(deep=True); changed.visits[0].turns[0].text = "Другая консультация с тем же ID."
    assert load_result(changed, **kwargs) is None
    assert load_result(s, directory=tmp_path, script=SCRIPT, catalog={"tariff": 101}) is None
    assert load_result(s, directory=tmp_path, script={"stages": [{"id": "needs"}]}, catalog=CATALOG) is None
    with pytest.raises(ValueError):
        save_result(s, [analysis("wrong")], **kwargs)
    assert not list(tmp_path.glob("*.tmp"))


def test_unsafe_shift_id_cannot_escape_output_directory(tmp_path):
    assert result_path("../../private", tmp_path).parent == tmp_path


def test_real_inputs_load_and_profile_without_closed_answers():
    from core.data import list_shift_paths, load_shift
    visits = [v for p in list_shift_paths() for v in load_shift(p).visits]
    # Размер датасета меняется при каждой перегенерации: раньше было 139,
    # сейчас 408. Тест должен проверять, что входы грузятся, а не их число.
    assert len(visits) >= 100
    assert all(profile_visit(v).intent for v in visits)
