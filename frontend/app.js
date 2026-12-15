/* 신촌 한 끼 화면: 검색 → 대시보드 → 질문 카드 → 날짜 몰림을 실제 API로 채운다.
   주소창에 ?place=<place_id>&q=<질문>을 주면 검색(LLM 호출)을 건너뛰고 그 매장을 바로 연다. */

const NS = "http://www.w3.org/2000/svg";
const REVIEW_COLLECTION_LIMIT = 500;
const $ = (id) => document.getElementById(id);
const pct = (x, d = 0) => `${(x * 100).toFixed(d)}%`;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

/* ---------------- API */
async function api(path, body) {
  const res = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const err = new Error(`${path} ${res.status}`);
    err.status = res.status;
    throw err;
  }
  return res.json();
}
const getDashboard = (id) => api(`/api/v1/places/${encodeURIComponent(id)}/dashboard`);
const getInsights = (id, query) => api(`/api/v1/places/${encodeURIComponent(id)}/query-insights`, { query });
const getSpikes = (id) => api(`/api/analytics/monthly-review-spikes/${encodeURIComponent(id)}`);
const search = (query) => api("/api/v1/search", { query });

/* ---------------- 근거 배지와 팝업: 화면에 받은 리뷰만 띄운다 */
let R = {}; // review_key → { text, date }
const shortDate = (d) => (d ? `’${d.slice(2, 4)}.${d.slice(5, 7)}` : "리뷰");
function cite(key) {
  const r = R[key];
  if (!r) return "";
  return `<cite data-r="${esc(key)}">${shortDate(r.date)}</cite>`;
}
const pop = $("pop");
function showPop(el) {
  const r = R[el.dataset.r];
  if (!r) return;
  pop.innerHTML = `<div class="d">리뷰 · ${r.date ?? "날짜 없음"} 방문</div>${esc(r.text)}`;
  pop.style.display = "block";
  const b = el.getBoundingClientRect();
  let top = b.bottom + 8;
  if (top + pop.offsetHeight > innerHeight - 8) top = b.top - pop.offsetHeight - 8;
  pop.style.left = `${Math.max(8, Math.min(b.left, innerWidth - pop.offsetWidth - 12))}px`;
  pop.style.top = `${Math.max(8, top)}px`;
}
document.addEventListener("mouseover", (e) => { const t = e.target.closest("cite[data-r]"); if (t) showPop(t); });
document.addEventListener("mouseout", (e) => { if (e.target.closest("cite[data-r]")) pop.style.display = "none"; });

function svgEl(tag, attrs, text) {
  const n = document.createElementNS(NS, tag);
  for (const k in attrs) n.setAttribute(k, attrs[k]);
  if (text !== undefined) n.textContent = text;
  return n;
}

/* ---------------- 매장 띠 */
function formatReviewCount(count) {
  if (count == null) return "-";
  if (count >= REVIEW_COLLECTION_LIMIT) return `${REVIEW_COLLECTION_LIMIT}개 이상`;
  return `${count.toLocaleString()}개`;
}

function renderStore(d, insights) {
  const category = (d.place.category || "").split(">").pop().trim();
  $("category").textContent = category;
  $("name").textContent = d.place.name;
  $("oneLinerBox").hidden = !d.one_liner;
  if (d.one_liner) {
    $("oneLiner").innerHTML = esc(d.one_liner.text) + " " + d.one_liner.evidence_review_keys.map((k) => cite(k)).join("");
  }
  $("reviewCount").textContent = formatReviewCount(d.review_count);
  $("mapLink").href = `https://map.naver.com/p/entry/place/${encodeURIComponent(d.place.place_id)}`;
  const mention = insights?.mention?.review_count > 0 ? insights.mention : null;
  $("focusStat").hidden = !mention;
  if (mention) {
    $("focusLabel").textContent = `"${mention.keyword}" 언급`;
    $("focusCount").textContent = `${mention.review_count}건`;
  }
}

/* ---------------- 내 질문에 맞을까? (검색 응답) */
function renderReason(result) {
  if (!result) {
    $("reason").innerHTML = '<span class="empty">검색을 거쳐 들어오면 이 매장이 질문에 맞는 이유를 보여줘요.</span>';
    $("evidence").innerHTML = "";
    return;
  }
  $("reason").textContent = result.reason;
  $("evidence").innerHTML = result.evidence.map((e) =>
    `<li>“${esc(e.quote)}” <cite>${shortDate(R[e.review_key]?.date ?? e.visit_date)}</cite></li>`).join("");
}

/* ---------------- 워드클라우드: 크기는 언급 수, 색은 불만 비율 */
function renderCloud(words) {
  const box = $("cloud");
  if (!words.length) {
    box.innerHTML = '<p class="empty">아직 키워드가 없어요.</p>';
    $("cloudPick").textContent = "";
    return;
  }
  const max = Math.max(...words.map((w) => w.mention_count), 1);
  const shuffled = words.map((w, i) => [w, (i * 7919) % words.length]).sort((a, b) => a[1] - b[1]).map(([w]) => w);
  box.innerHTML = shuffled.map((w) => {
    const size = 13 + Math.sqrt(w.mention_count / max) * 23;
    const negShare = w.negative_count / w.mention_count;
    const enoughNeg = w.negative_count >= 3; // 불만이 1~2건뿐이면 색을 바꾸지 않는다
    const color = enoughNeg && negShare >= 0.5 ? "#b5452e" : enoughNeg && negShare >= 0.3 ? "#a4581f" : "#2f7054";
    return `<button type="button" data-w="${esc(w.word)}" style="font-size:${size.toFixed(0)}px;color:${color}">${esc(w.word)}</button>`;
  }).join("");
  $("cloudPick").textContent = "단어를 누르면 칭찬·불만 건수를 보여줘요.";
  box.querySelectorAll("button").forEach((btn) => btn.addEventListener("click", () => {
    box.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", x === btn));
    const w = words.find((x) => x.word === btn.dataset.w);
    $("cloudPick").innerHTML = `<b>${esc(w.word)}</b> 리뷰 ${w.mention_count}건 · 칭찬 ${w.positive_count}${cite(w.positive_review_key)} · 불만 ${w.negative_count}${cite(w.negative_review_key)}`;
  }));
}

/* ---------------- 감성 분석 */
function renderSentiment(s) {
  if (!s) {
    $("sentNote").textContent = "";
    $("sentBody").innerHTML = '<p class="empty">감성 분류 결과가 없어요.</p>';
    return;
  }
  const total = s.positive_count + s.neutral_count + s.negative_count;
  const parts = [["긍정", s.positive_count, "#44856a"], ["중립", s.neutral_count, "#a9b5ad"], ["부정", s.negative_count, "#c7623f"]];
  $("sentNote").textContent = `글 리뷰 ${total}건 분류`;
  $("sentBar").innerHTML = parts.map(([, n, c]) =>
    `<div style="width:${(n / total) * 100}%;background:${c}">${n / total >= 0.06 ? pct(n / total) : ""}</div>`).join("");
  $("sentLegend").innerHTML = parts.map(([l, n, c]) => `<span><i style="background:${c}"></i>${l} ${n}건</span>`).join("");
  const bars = (items, color) => {
    const max = Math.max(...items.map((x) => x.count), 1);
    return items.map((x) => `
      <div class="bar-row"><span>${esc(x.keyword)}</span>
        <div class="track"><div class="fill" style="width:${(x.count / max) * 100}%;background:${color}"></div></div>
        <span class="num">${x.count}</span></div>`).join("") || '<p class="note">눈에 띄는 언급이 없어요</p>';
  };
  $("praise").innerHTML = bars(s.praise, "#44856a");
  $("complaints").innerHTML = bars(s.complaints, "#c7623f");
}

/* ---------------- 리뷰 믿어도 될까? (사진 비율 + 날짜 몰림) */
function renderTrust(photoRatio, spikes, reviewCount) {
  const status = $("trustStatus");
  const svg = $("monthChart");
  svg.innerHTML = "";
  const hasMonthlyData = Boolean(spikes?.monthly_data?.length);
  $("reviewLimitNote").hidden = !(reviewCount >= REVIEW_COLLECTION_LIMIT && hasMonthlyData);
  if (!hasMonthlyData) {
    status.className = "pill pill-gray";
    status.textContent = "날짜 자료 없음";
    $("signals").innerHTML = signal("사진 리뷰", photoRatio == null ? "-" : pct(photoRatio), "전체 리뷰 중 사진이 있는 리뷰", false);
    $("monthNote").textContent = "";
    return;
  }
  const spikeMonths = spikes.spike_months;
  if (spikeMonths.length) {
    status.className = "pill pill-warn";
    status.textContent = `리뷰 몰린 달 ${spikeMonths.length}개`;
  } else {
    status.className = "pill pill-ok";
    status.textContent = "날짜 몰림 없음";
  }
  const top = spikes.monthly_data.find((m) => m.month === spikeMonths[0]);
  $("signals").innerHTML =
    signal("사진 리뷰", photoRatio == null ? "-" : pct(photoRatio), "전체 리뷰 중 사진이 있는 리뷰", false) +
    signal("날짜 몰림",
      top ? `${top.display_label} ${top.review_count}건` : "고르게 분포",
      `평소 한 달 ${spikes.median}건 · 기준 ${spikes.threshold}건 초과`,
      spikeMonths.length > 0);

  const data = spikes.monthly_data;
  const max = Math.max(...data.map((m) => m.review_count), 1);
  const w = 300 / data.length;
  data.forEach((m, i) => {
    const h = (m.review_count / max) * 48;
    const bar = svgEl("rect", { x: 10 + i * w, y: 54 - h, width: Math.max(w - 1, 1), height: h, fill: m.is_spike ? "#d07a37" : "#9fc2ae" });
    bar.append(svgEl("title", {}, `${m.month} · ${m.review_count}건`));
    svg.append(bar);
  });
  svg.append(svgEl("text", { x: 10, y: 67 }, spikes.date_range.start_month.replace("-", ".")));
  svg.append(svgEl("text", { x: 310, y: 67, "text-anchor": "end" }, spikes.date_range.end_month.replace("-", ".")));
  $("monthNote").textContent = `월별 리뷰 수 (최대 ${max}건)${spikeMonths.length ? " · 주황은 평소의 3배 넘게 몰린 달" : ""}`;
}
function signal(label, value, desc, warn) {
  return `<div class="signal ${warn ? "warn" : ""}"><span>${esc(label)}</span><b>${esc(value)}</b><span>${esc(desc)}</span></div>`;
}

/* ---------------- 리뷰 목록 */
function renderReviews(reviews) {
  $("reviewsTitle").textContent = `리뷰 ${reviews.length}개 보기`;
  $("reviewList").innerHTML = reviews.map((r) =>
    `<li><span class="d">${r.visit_date ?? "날짜 없음"} 방문</span>${esc(r.text)}</li>`).join("")
    || '<li class="empty">보여줄 리뷰가 없어요.</li>';
}

/* ---------------- 흐름 */
function setStatus(text) {
  $("status").textContent = text;
  $("status").hidden = !text;
}

async function openPlace(placeId, query, searchResult) {
  setStatus("매장 리포트를 불러오는 중이에요…");
  const [dashboard, insights, spikes] = await Promise.all([
    getDashboard(placeId),
    query && query.length >= 5 ? getInsights(placeId, query).catch(() => null) : Promise.resolve(null),
    getSpikes(placeId).catch(() => null),
  ]);
  R = {};
  for (const r of dashboard.reviews) R[r.review_key] = { text: r.text, date: r.visit_date };
  for (const e of searchResult?.evidence ?? []) R[e.review_key] ??= { text: e.quote, date: e.visit_date };

  $("rank").hidden = !searchResult;
  renderStore(dashboard, insights);
  renderReason(searchResult);
  renderCloud(dashboard.word_cloud);
  renderSentiment(dashboard.sentiment);
  renderTrust(dashboard.photo_ratio, spikes?.restaurants?.[0], dashboard.review_count);
  renderReviews(dashboard.reviews);
  setStatus("");
  $("page").hidden = false;
}

async function run(query, placeId) {
  const button = $("searchButton");
  button.disabled = true;
  $("page").hidden = true;
  try {
    if (placeId) {
      await openPlace(placeId, query, null);
      return;
    }
    setStatus("리뷰를 읽고 매장을 고르는 중이에요… (10초 정도 걸려요)");
    const { results } = await search(query);
    if (!results.length) {
      setStatus("질문에 맞는 매장을 찾지 못했어요. 조건을 조금 바꿔서 다시 물어봐 주세요.");
      return;
    }
    await openPlace(results[0].place_id, query, results[0]);
  } catch (err) {
    if (err.status === 422) setStatus("질문을 5~200자로 입력해 주세요.");
    else if (err.status === 404) setStatus("매장을 찾지 못했어요.");
    else setStatus("서버에서 답을 받지 못했어요. 잠시 뒤 다시 시도해 주세요.");
    console.error(err);
  } finally {
    button.disabled = false;
  }
}

$("searchForm").addEventListener("submit", (e) => {
  e.preventDefault();
  const query = $("queryInput").value.trim();
  if (!query) return;
  history.replaceState(null, "", `?q=${encodeURIComponent(query)}`);
  run(query, null);
});

const params = new URLSearchParams(location.search);
const initialQuery = params.get("q") || "";
$("queryInput").value = initialQuery;
if (params.get("place")) run(initialQuery, params.get("place"));
else if (initialQuery) run(initialQuery, null);
