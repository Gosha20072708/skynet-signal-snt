/* Панель руководителя. Ванильный JS, без сборки и без сети: страница должна
   открываться двойным щелчком по index.html. Данные приходят из data/dataset.js
   как window.SIGNAL_DATA — локальный fetch браузер запрещает. */

(function () {
  "use strict";

  var D = window.SIGNAL_DATA;
  if (!D) {
    document.getElementById("nodata").hidden = false;
    return;
  }

  var COLORS = {
    sold: "#1f5fd6", handled: "#4b7bbf", clean: "#2e9e6b",
    undersold: "#d9a227", failed: "#d4452f", oversold: "#8a5bd6", noise: "#aab1bb"
  };
  var BUCKET = {};
  D.buckets_meta.forEach(function (b) { BUCKET[b.key] = b; });

  var byId = {};
  D.visits.forEach(function (v) { byId[v.visit_id] = v; });

  /* anchor — визит, вокруг которого крутится выбор периода. Он не меняется
     при переключении шкалы, поэтому день → месяц → неделя возвращает в ту же
     точку календаря, а не в начало месяца. */
  var state = { grain: "week", period: null, anchor: null, village: "", manager: "", bucket: "" };

  var $ = function (id) { return document.getElementById(id); };
  var esc = function (s) {
    return String(s == null ? "" : s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  };

  /* ---- подготовка управления ------------------------------------------ */

  $("meta").textContent =
    D.totals.visits + " визитов · " + D.periods.day.length + " смен · " +
    D.villages.length + " посёлка · разбор от " + D.generated_at.slice(0, 10);

  D.villages.forEach(function (v) {
    $("village").insertAdjacentHTML("beforeend",
      '<option value="' + esc(v.name) + '">' + esc(v.name) + "</option>");
  });
  D.managers.forEach(function (m) {
    $("manager").insertAdjacentHTML("beforeend",
      '<option value="' + esc(m.name) + '">' + esc(m.name) + "</option>");
  });

  /* К какому дню, неделе и месяцу относится каждый визит. Нужно, чтобы при
     смене шкалы остаться на том же месте календаря, а не прыгать в конец. */
  var owner = { day: {}, week: {}, month: {} };
  Object.keys(owner).forEach(function (grain) {
    D.periods[grain].forEach(function (p) {
      p.visit_ids.forEach(function (id) { owner[grain][id] = p.key; });
    });
  });

  function periodByKey(grain, key) {
    return D.periods[grain].filter(function (p) { return p.key === key; })[0];
  }

  function firstVisitOf(grain, key) {
    var p = key ? periodByKey(grain, key) : null;
    return p && p.visit_ids.length ? p.visit_ids[0] : null;
  }

  function fillPeriods(selected) {
    var list = D.periods[state.grain];
    $("period").innerHTML =
      '<option value="">Весь период</option>' +
      list.map(function (p) {
        return '<option value="' + esc(p.key) + '">' + esc(p.label) +
          " · " + p.metrics.visits + "</option>";
      }).join("");
    state.period = selected && periodByKey(state.grain, selected) ? selected : "";
    $("period").value = state.period;
  }

  /* ---- выборка -------------------------------------------------------- */

  function currentVisits() {
    var rows;
    if (state.period) {
      var p = D.periods[state.grain].filter(function (x) { return x.key === state.period; })[0];
      rows = p ? p.visit_ids.map(function (id) { return byId[id]; }) : [];
    } else {
      rows = D.visits.slice();
    }
    return rows.filter(function (v) {
      return (!state.village || v.village === state.village) &&
        (!state.manager || v.manager === state.manager);
    });
  }

  function countBuckets(rows) {
    var c = {};
    rows.forEach(function (v) { if (v.bucket) c[v.bucket] = (c[v.bucket] || 0) + 1; });
    return c;
  }

  /* ---- отрисовка ------------------------------------------------------ */

  function renderTiles(rows, counts) {
    var analyzed = rows.filter(function (v) { return v.analyzed; });
    var business = analyzed.filter(function (v) { return v.bucket !== "noise"; });
    var sold = counts.sold || 0, failed = counts.failed || 0;
    var worse = analyzed.filter(function (v) { return v.mood && v.mood.trend === "worsened"; }).length;
    var tiles = [
      [rows.length, "визитов", false,
        "Все разговоры за выбранный период, включая тех, кто зашёл поговорить."],
      [business.length ? Math.round(100 * sold / business.length) + "%" : "—", "конверсия в заявку", false,
        "Доля деловых визитов, где услуга оформлена. Болтовня в знаменатель не идёт."],
      [failed, "обращений потеряно", failed > 0,
        "Человек пришёл с делом и ушёл ни с чем: заявка не оформлена или оформлена так, что мастера по ней не отправить."],
      [business.length ? Math.round(100 * failed / business.length) + "%" : "—", "доля потерь", failed > 0,
        "Потерянные обращения к числу деловых визитов."],
      [worse, "ушли хуже, чем пришли", false,
        "Агент сравнивает настроение посетителя в начале и в конце разговора. Здесь — сколько ушли раздражённее, чем зашли. Открой любой такой визит: в блоке «Эмоции» видно, какая реплика испортила разговор."],
      [counts.noise || 0, "зашли не по делу", false,
        "Зашли поговорить или вообще не разговор с посетителем. В конверсию не входят."]
    ];
    $("tiles").innerHTML = tiles.map(function (t) {
      return '<div class="tile' + (t[2] ? " alarm" : "") + '" title="' + esc(t[3] || "") +
        '"><b>' + esc(t[0]) + "</b><span>" + esc(t[1]) + "</span></div>";
    }).join("");
  }

  function renderDonut(counts) {
    var order = D.buckets_meta.map(function (b) { return b.key; });
    var total = order.reduce(function (s, k) { return s + (counts[k] || 0); }, 0);
    var R = 46, C = 2 * Math.PI * R, off = 0;
    var svg = ['<circle cx="60" cy="60" r="' + R + '" fill="none" stroke="#eef0f3" stroke-width="16"/>'];
    order.forEach(function (k) {
      var n = counts[k] || 0;
      if (!n) return;
      var len = C * n / total;
      svg.push('<circle cx="60" cy="60" r="' + R + '" fill="none" stroke="' + COLORS[k] +
        '" stroke-width="16" stroke-dasharray="' + len.toFixed(2) + " " + (C - len).toFixed(2) +
        '" stroke-dashoffset="' + (-off).toFixed(2) + '" transform="rotate(-90 60 60)"/>');
      off += len;
    });
    var lost = counts.failed || 0;
    svg.push('<text class="hole-num" x="60" y="58" text-anchor="middle">' +
      (total ? Math.round(100 * lost / total) : 0) + "%</text>");
    svg.push('<text class="hole-cap" x="60" y="70" text-anchor="middle">потеряно</text>');
    $("donut").innerHTML = svg.join("");

    $("legend").innerHTML = D.buckets_meta.map(function (b) {
      var n = counts[b.key] || 0;
      return '<li title="' + esc(b.hint) + '"><i class="dot" style="background:' + COLORS[b.key] +
        '"></i><span class="nm">' + esc(b.label) + '</span><span class="vl">' + n +
        '</span><span class="pc">' + (total ? Math.round(100 * n / total) : 0) + "%</span></li>";
    }).join("");
  }

  function renderWeekdays(rows) {
    // Столбец — вся активность дня недели относительно самого загруженного
    // дня, тёмная часть — визиты по делу. Доля оформленных заявок здесь стояла
    // раньше, но в понедельник она нулевая, и график выглядел сломанным.
    var by = {};
    rows.forEach(function (v) {
      var d = by[v.weekday] || (by[v.weekday] = { n: 0, biz: 0, label: v.weekday_label });
      d.n++;
      if (v.bucket !== "noise") d.biz++;
    });
    var names = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"];
    var max = 1;
    for (var k in by) max = Math.max(max, by[k].n);
    $("weekdays").innerHTML = names.map(function (nm, i) {
      var d = by[i] || { n: 0, biz: 0 };
      var h = Math.round(100 * d.n / max);
      var f = d.n ? Math.round(100 * d.biz / d.n) : 0;
      return '<div class="bar" title="' + nm + ": " + d.n + " визитов, из них " +
        d.biz + ' по делу">' +
        '<div class="val">' + (d.n || "") + "</div>" +
        '<div class="stack" style="height:' + h + '%">' +
        '<i class="fill" style="height:' + f + '%"></i></div>' +
        '<div class="cap">' + nm + "</div></div>";
    }).join("");
  }

  function renderVillages(rows) {
    var by = {};
    rows.forEach(function (v) {
      var g = by[v.village] || (by[v.village] = { n: 0, c: {} });
      g.n++;
      if (v.bucket) g.c[v.bucket] = (g.c[v.bucket] || 0) + 1;
    });
    var order = D.buckets_meta.map(function (b) { return b.key; });
    $("villages").innerHTML = Object.keys(by).sort().map(function (name) {
      var g = by[name];
      var business = g.n - (g.c.noise || 0);
      var stack = order.map(function (k) {
        var n = g.c[k] || 0;
        return n ? '<i style="width:' + (100 * n / g.n) + "%;background:" + COLORS[k] + '"></i>' : "";
      }).join("");
      function row(label, val, bad) {
        return '<div class="vrow' + (bad ? " bad" : "") + '"><span>' + label + "</span><b>" + val + "</b></div>";
      }
      return '<div class="vil"><h3>' + esc(name) + "</h3>" +
        '<div class="sub">' + g.n + " визитов</div>" +
        '<div class="vstack">' + stack + "</div>" +
        row("Оформлено заявок", g.c.sold || 0) +
        row("Обращений отработано", (g.c.handled || 0) + (g.c.clean || 0)) +
        row("Обращений потеряно", g.c.failed || 0, (g.c.failed || 0) > 0) +
        row("Конверсия", business ? Math.round(100 * (g.c.sold || 0) / business) + "%" : "—") +
        "</div>";
    }).join("");
  }

  function renderChips(counts) {
    var total = Object.keys(counts).reduce(function (s, k) { return s + counts[k]; }, 0);
    $("bucketchips").innerHTML =
      '<button class="chip' + (state.bucket ? "" : " on") + '" data-b="">Все <span class="n">' +
      total + "</span></button>" +
      D.buckets_meta.filter(function (b) { return counts[b.key]; }).map(function (b) {
        return '<button class="chip' + (state.bucket === b.key ? " on" : "") +
          '" data-b="' + b.key + '" title="' + esc(b.hint) + '">' + esc(b.label) +
          ' <span class="n">' + counts[b.key] + "</span></button>";
      }).join("");
  }

  function moodCell(v) {
    if (!v.mood) return '<span class="mood-flat">—</span>';
    var cls = v.mood.trend === "improved" ? "mood-up" : v.mood.trend === "worsened" ? "mood-down" : "mood-flat";
    var arrow = v.mood.trend === "improved" ? "↑" : v.mood.trend === "worsened" ? "↓" : "→";
    return '<span class="' + cls + '">' + arrow + " " + esc(v.mood_label) + "</span>";
  }

  function renderTable(rows) {
    var shown = rows.filter(function (v) { return !state.bucket || v.bucket === state.bucket; });
    shown.sort(function (a, b) {
      return a.date === b.date ? (a.started_at < b.started_at ? -1 : 1) : (a.date < b.date ? -1 : 1);
    });
    $("rowcount").textContent = shown.length + " из " + rows.length;
    /* Пустая выборка встречается часто: день с двумя визитами плюс фильтр по
       посёлку дают ноль строк. Молча пустая таблица выглядит как поломка. */
    if (!shown.length) {
      $("rows").innerHTML = '<tr><td colspan="8" class="empty">' +
        "Под эти условия не попал ни один визит. Снимите фильтр или выберите " +
        "в списке «Весь период».</td></tr>";
      return;
    }
    $("rows").innerHTML = shown.slice(0, 400).map(function (v) {
      var b = v.bucket ? BUCKET[v.bucket] : null;
      return '<tr data-id="' + esc(v.visit_id) + '">' +
        "<td>" + esc(v.date_label) + "</td><td>" + esc(v.started_at) + "</td>" +
        "<td>" + esc(v.village.replace("СНТ ", "")) + "</td><td>" + esc(v.manager) + "</td>" +
        "<td>" + esc(v.visit_type_label || "—") + "</td>" +
        "<td>" + (b ? '<span class="tag" style="background:' + COLORS[v.bucket] + '">' +
          esc(b.label) + "</span>" : "—") + "</td>" +
        "<td>" + moodCell(v) + "</td>" +
        '<td class="num">' + (v.analyzed ? v.gaps.length : "—") + "</td></tr>";
    }).join("");
  }

  /* ---- панель разбора ------------------------------------------------- */

  function openVisit(id) {
    var v = byId[id];
    if (!v) return;
    var ev = {};
    function mark(list, why) {
      (list || []).forEach(function (i) { ev[i] = why; });
    }
    v.gaps.forEach(function (g) { mark(g.evidence, g.name); });
    (v.refusal_reasons || []).forEach(function (r) { mark(r.evidence, r.label); });
    (v.facts || []).forEach(function (f) { mark([f.turn_idx], "факт: " + f.status); });
    if (v.break_point) mark([v.break_point.turn_idx], "точка перелома");
    if (v.overreach) mark(v.overreach.evidence, "сделано лишнее");
    if (v.mood) mark(v.mood.evidence, "настроение");

    var html = "<h3>" + esc(v.visit_type_label || "Визит") + "</h3>" +
      '<div class="who">' + esc(v.date_label) + " · " + esc(v.weekday_label) + " · " +
      esc(v.started_at) + " · " + esc(v.village) + " · " + esc(v.manager) +
      (v.confidence && v.confidence !== "high"
        ? ' · <span class="badge warn">тип определён неуверенно</span>' : "") + "</div>";

    if (v.analyzed) {
      html += '<p><span class="badge" style="border-color:' + COLORS[v.bucket] + ";color:" +
        COLORS[v.bucket] + '">' + esc(BUCKET[v.bucket].label) + "</span>" +
        '<span class="badge">' + esc(v.outcome_label) + "</span>" +
        (v.mood ? '<span class="badge">' + esc(v.mood_label) + " · " +
          esc(D.trend_labels[v.mood.trend]) + "</span>" : "") + "</p>";

      if (v.mood && v.mood.why) html += "<p>" + esc(v.mood.why) + "</p>";

      if (v.overreach) {
        html += "<h4>Сделано лишнего</h4><div class='finding missed'><b>" +
          esc(v.overreach.kind) + "</b>" + esc(v.overreach.why) +
          ' <span class="ev" data-go="' + v.overreach.evidence[0] + '">реплика ' +
          v.overreach.evidence.join(", ") + "</span></div>";
      }

      if (v.gaps.length) {
        html += "<h4>Точки роста (" + v.gaps.length + ")</h4>" + v.gaps.map(function (g) {
          return '<div class="finding ' + g.status + '"><b>' + esc(g.name) +
            (g.status === "missed" ? " — пропущен" : " — частично") + "</b>" +
            esc(g.comment) + (g.evidence.length
              ? ' <span class="ev" data-go="' + g.evidence[0] + '">реплика ' +
                g.evidence.join(", ") + "</span>" : "") + "</div>";
        }).join("");
      } else {
        html += "<h4>Точки роста</h4><p>Замечаний нет: весь применимый сценарий пройден.</p>";
      }

      if (v.break_point) {
        html += "<h4>Точка перелома</h4><div class='finding'>" + esc(v.break_point.why) +
          ' <span class="ev" data-go="' + v.break_point.turn_idx + '">реплика ' +
          v.break_point.turn_idx + "</span></div>";
      }

      if ((v.facts || []).length) {
        html += "<h4>Проверка фактов по каталогу</h4>" + v.facts.map(function (f) {
          return '<div class="finding' + (f.status === "wrong" ? " missed" : "") + '"><b>' +
            esc(f.claim) + "</b>" + (f.expected ? "ожидалось: " + esc(f.expected) : "") +
            ' <span class="ev" data-go="' + f.turn_idx + '">реплика ' + f.turn_idx + "</span></div>";
        }).join("");
      }
    } else {
      html += "<p>Визит ещё не разобран моделью. Расшифровка ниже.</p>";
    }

    html += "<h4>Расшифровка</h4>" + v.turns.map(function (t) {
      return '<div class="turn ' + t.speaker + (ev[t.idx] !== undefined ? " ev" : "") +
        '" id="t' + t.idx + '"><span class="n">' + t.idx + '</span><span><span class="sp">' +
        esc(t.role) + ":</span> " + esc(t.text) +
        (ev[t.idx] ? ' <span class="badge">' + esc(ev[t.idx]) + "</span>" : "") +
        "</span></div>";
    }).join("");

    $("panel-body").innerHTML = html;
    $("panel").hidden = false;
    $("panel").scrollTop = 0;
  }

  /* ---- события -------------------------------------------------------- */

  function draw() {
    var rows = currentVisits();
    var counts = countBuckets(rows);
    renderTiles(rows, counts);
    renderDonut(counts);
    renderWeekdays(rows);
    renderVillages(rows);
    renderChips(counts);
    renderTable(rows);
  }

  $("grain").addEventListener("click", function (e) {
    var b = e.target.closest("button[data-grain]");
    if (!b || b.dataset.grain === state.grain) return;

    /* Раньше клик по шкале только перезаполнял список периодов, а выбор
       сбрасывал на «весь период» — цифры на экране не менялись, и кнопка
       выглядела сломанной. Теперь шкала сама открывает период: тот, в
       который попадает уже открытый отрезок, а если смотрели всё целиком —
       последний по календарю. Вернуться ко всем данным можно пунктом
       «Весь период» в списке рядом. */
    var anchor = state.anchor;
    state.grain = b.dataset.grain;
    [].forEach.call(this.children, function (x) {
      x.classList.toggle("on", x === b);
      x.setAttribute("aria-selected", x === b ? "true" : "false");
    });
    var list = D.periods[state.grain];
    fillPeriods((anchor && owner[state.grain][anchor]) || list[list.length - 1].key);
    draw();
  });
  $("period").addEventListener("change", function () {
    state.period = this.value;
    state.anchor = firstVisitOf(state.grain, this.value);
    draw();
  });
  $("village").addEventListener("change", function () { state.village = this.value; draw(); });
  $("manager").addEventListener("change", function () { state.manager = this.value; draw(); });
  $("bucketchips").addEventListener("click", function (e) {
    var c = e.target.closest(".chip");
    if (!c) return;
    state.bucket = c.dataset.b;
    draw();
  });
  $("rows").addEventListener("click", function (e) {
    var tr = e.target.closest("tr");
    if (!tr) return;
    [].forEach.call(this.children, function (x) { x.classList.toggle("sel", x === tr); });
    openVisit(tr.dataset.id);
  });
  $("panel-body").addEventListener("click", function (e) {
    var s = e.target.closest("[data-go]");
    if (!s) return;
    var el = document.getElementById("t" + s.dataset.go);
    if (!el) return;
    el.scrollIntoView({ block: "center", behavior: "smooth" });
    el.classList.remove("flash");
    void el.offsetWidth;
    el.classList.add("flash");
  });
  $("close").addEventListener("click", function () { $("panel").hidden = true; });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") $("panel").hidden = true;
  });

  fillPeriods();
  draw();
})();
