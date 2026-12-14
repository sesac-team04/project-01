const $ = id => document.getElementById(id);
const e = x => String(x ?? '').replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
const n = x => Number(x).toLocaleString('ko-KR');
const pct = x => Math.round((x || 0) * 100) + '%';
let current;
function wordCloud(words) {
  if (!words.length) return '<p class="note">두 건 이상 반복된 키워드가 없습니다.</p>';
  const scale = Math.sqrt(words[0].count);
  const buttons = words.map(({word,count}) => {
    const size = (0.85 + 1.65 * Math.sqrt(count) / scale).toFixed(2);
    const label = word+' · '+n(count)+'건';
    return '<button type="button" aria-pressed="false" data-keyword="'+e(label)+'" title="'+e(label)+
      '" aria-label="'+e(label)+'" style="--size:'+size+'rem">'+e(word)+'</button>';
  });
  return '<div class="cloud" aria-label="리뷰 키워드 워드 클라우드">'+buttons.join('')+
    '</div><p class="note cloud-selection" aria-live="polite">키워드를 누르면 언급 건수를 볼 수 있습니다.</p>';
}
function view(data) {
  if (!data.place) {
    const issues = data.issues || [];
    return '<section class="sheet issue"><h2>' + (issues.length ? '추천을 보류했습니다' : '조건에 맞는 매장을 찾지 못했습니다') + '</h2>' +
      (issues.length ? '<ul>'+issues.map(x=>'<li>'+e(x)+'</li>').join('')+'</ul>' :
       '<p>수집한 메뉴와 적용 가능한 조건에서 일치하는 매장이 없었습니다.</p>') + '</section>';
  }
  const p = data.place;
  const chart = Object.entries(p.signals).map(([label,count]) => {
    const ratio = Math.min(1, count / Math.max(p.review_count,1));
    return '<div class="bar-row"><span>'+e(label)+'</span><div class="track" aria-hidden="true"><div class="fill" style="width:'+ratio*100+'%"></div></div><span class="measure">'+n(count)+'건 · '+pct(ratio)+'</span></div>';
  }).join('');
  const keys = data.keywords.map(v => v.toLowerCase());
  const menus = [...p.menus].sort((a,b) => Number(keys.includes(b.name.toLowerCase())) - Number(keys.includes(a.name.toLowerCase())));
  const menuRow = m => '<div class="menu"><span>'+e(m.name)+'</span><strong>'+e(m.price || '가격 미확인')+'</strong></div>';
  const reviews = p.reviews.map(r => '<blockquote id="'+e(r.id)+'"><span class="review-meta">['+e(r.id)+'] '+e(r.date || '방문일 미상')+
     (r.photo?' · 사진 리뷰':'')+'</span><p>'+e(r.text)+'</p></blockquote>').join('');
  const insights = (data.insights || []).map(x => '<div class="insight"><strong>'+e(x.title)+'</strong><p>'+e(x.text)+'</p><div class="links">'+
    x.refs.map(r=>'<a href="#'+e(r)+'">['+e(r)+']</a>').join('')+'</div></div>').join('');
  return '<article aria-label="1위 매장"><section class="sheet"><div class="head"><div><span class="badge">검색 결과 1위</span><h2>'+e(p.name)+
    '</h2><div class="sub">'+e([p.category,p.address].filter(Boolean).join(' · '))+'</div></div><div class="sub">'+e(data.mode) +
    '</div></div><div class="metrics"><div class="metric"><span>캠퍼스 저장 거리</span><strong>'+e(p.distance ? n(p.distance)+'m':'미확인')+
    '</strong></div><div class="metric"><span>본문 리뷰</span><strong>'+n(p.review_count)+'건</strong></div><div class="metric"><span>사진 첨부 비율</span><strong>'+
    pct(p.photo_ratio)+'</strong></div></div>'+ (data.notice?'<p class="note">'+e(data.notice)+'</p>':'')+
    (data.keywords.length?'<div class="meta" aria-label="인식한 검색 표현">'+data.keywords.slice(0,12).map(k=>'<span>'+e(k)+'</span>').join('')+'</div>':'')+
    '</section><div class="cols"><section class="sheet"><h3>리뷰에서 자주 나온 주제</h3><p class="note">본문 리뷰 전체 기준 · 두 건 이상 언급된 주제 · 만족도 점수와는 별개</p>'+
    (chart || '<p class="note">집계할 주제 언급이 부족합니다.</p>')+'</section><section class="sheet"><h3>수집 메뉴</h3>'+
    (menus.slice(0,5).map(menuRow).join('') || '<p class="note">표시할 메뉴가 없습니다.</p>')+
    (menus.length>5?'<details><summary>나머지 메뉴 '+n(menus.length-5)+'개</summary>'+menus.slice(5).map(menuRow).join('')+'</details>':'')+
    '</section></div>'+
    (insights?'<section class="sheet"><h3>AI 리뷰 요약</h3><p class="note">아래 검색 근거 리뷰의 발췌를 바탕으로 작성했습니다.</p><div class="insights">'+insights+'</div></section>':'')+
    '<section class="sheet"><h3>리뷰 워드 클라우드</h3><p class="note">1위 매장의 전체 본문 리뷰 기준 · 글자가 클수록 더 많은 리뷰에서 언급된 키워드입니다.</p>'+
    wordCloud(p.word_cloud || [])+'</section>'+
    '<section class="sheet"><h3>검색 근거 리뷰</h3><div class="reviews">'+(reviews||'<p class="note">표시할 리뷰 근거가 없습니다.</p>')+'</div></section></article>';
}
async function search() {
  const query = $('query').value.trim();
  if (!query) return;
  current?.abort();
  const token = current = new AbortController();
  $('submit').disabled = true;
  $('status').textContent = '메뉴와 리뷰 근거를 찾고 있습니다…';
  $('results').innerHTML = '';
  try {
    const response = await fetch('/api/search',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({query,ai:$('ai').checked}),signal:token.signal});
    const data = await response.json();
    if (token !== current) return;
    $('status').textContent = data.place ? '조건 검토 후 상위 후보 중 1위 매장을 표시합니다.' : '';
    $('results').innerHTML = view(data);
  } catch (err) {
    if (token === current) $('status').textContent = '데모 서버에 연결할 수 없습니다.';
  } finally {
    if (token === current) $('submit').disabled = false;
  }
}
$('search').addEventListener('submit', ev => {ev.preventDefault(); search();});
$('results').addEventListener('click', ev => {
  const selected = ev.target.closest('button[data-keyword]');
  if (!selected) return;
  const cloud = selected.closest('.cloud');
  cloud.querySelectorAll('button').forEach(button => button.setAttribute('aria-pressed', String(button === selected)));
  cloud.nextElementSibling.textContent = selected.dataset.keyword;
});
document.querySelectorAll('.examples button').forEach(btn => btn.addEventListener('click', () => {$('query').value=btn.textContent; search();}));
fetch('/api/data').then(r=>r.json()).then(d=>{
  $('coverage').textContent='매장 '+n(d.places)+'곳 · 본문 리뷰 '+n(d.reviews)+'건 · 메뉴 '+n(d.menus)+'건';
  $('ai').disabled=!d.ai;
  if(!d.ai) $('ai-caption').textContent='OpenAI API 키를 설정한 뒤 사용할 수 있습니다.';
}).catch(()=>{});
search();
