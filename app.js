const $ = (s) => document.querySelector(s);
const sidebar = $('.sidebar');
const menuToggle = $('#menu-toggle');
function closeMobileMenu(){
  if (!sidebar.classList.contains('menu-open')) return;
  sidebar.classList.remove('menu-open');
  menuToggle.setAttribute('aria-expanded','false');
  menuToggle.setAttribute('aria-label','Mở menu');
}
menuToggle.addEventListener('click',()=>{
  const open=sidebar.classList.toggle('menu-open');
  menuToggle.setAttribute('aria-expanded',String(open));
  menuToggle.setAttribute('aria-label',open?'Đóng menu':'Mở menu');
});
const topics = [
  ['Giảng viên', 67, 24, 9, 1120], ['Nội dung', 42, 17, 41, 945],
  ['Cơ sở', 51, 21, 28, 680], ['Khác', 48, 35, 17, 500],
];
const words = [['deadline',312],['bài tập',268],['khó hiểu',227],['project',182],['thời gian',151]];
const scopeTotals = {'Tất cả':3245,'Chung':426,'M01 · Python cơ bản':245,'M02 · Toán cho AI':189,'M03 · Machine Learning':312};
const sampleFeedback = [
  {id:'#A7F3',course:'M01',text:'Slide không rõ ràng, nhiều chỗ khó hiểu, deadline lại quá gấp',topic:'Curriculum',sentiment:'Negative',score:'−4.2'},
  {id:'#B2C8',course:'M03',text:'Bài tập project có hướng dẫn chưa rõ, thời gian nộp khá gấp',topic:'Bài tập',sentiment:'Negative',score:'−3.9'},
  {id:'#C490',course:'M02',text:'Giảng viên giải thích dễ hiểu, có ví dụ thực tế',topic:'Giảng viên',sentiment:'Positive',score:'+4.6'},
];
function renderBars(mode='percent') {
  $('#topic-bars').innerHTML = topics.map(([name,...row]) => {const total=row.pop();return `<div class="topic-row"><span>${name}</span><div class="bar">${row.map((v,i)=>`<i class="${['positive','neutral','negative'][i]}" style="width:${v}%">${v>=18?(mode==='percent'?v+'%':Math.round(total*v/100).toLocaleString('vi-VN')):''}</i>`).join('')}</div></div>`}).join('');
}
function renderWords(query='') {
  if ($('#scope').value !== 'Tất cả') { $('#keyword-list').innerHTML='<small>Chưa có số liệu từ khóa theo phạm vi đã chọn.</small>'; return; }
  const filtered=words.filter(([word])=>word.toLocaleLowerCase('vi').includes(query.toLocaleLowerCase('vi')));
  $('#keyword-list').innerHTML=filtered.length?filtered.map(([word,count])=>`<div class="keyword"><span>${word}</span><div class="track"><i style="width:${count/3.3}%"></i></div><small>${count}</small></div>`).join(''):'<small>Không tìm thấy từ khóa phù hợp</small>';
}
function renderDetailRows(){
  const selectedScope=$('#scope').value;
  const selectedSentiment=$('#sentiment').value;
  const query=$('#search').value.trim().toLocaleLowerCase('vi');
  const rows=sampleFeedback.filter(row=>(selectedScope==='Tất cả'||row.course===selectedScope.slice(0,3))&&(selectedSentiment==='Tất cả'||row.sentiment===selectedSentiment)&&`${row.id} ${row.text} ${row.topic}`.toLocaleLowerCase('vi').includes(query));
  $('#detail-rows').innerHTML=rows.length?rows.map(row=>`<div><b>${row.id}</b><span>${row.course}</span><span>${row.text}</span><span>${row.topic}</span><b class="${row.sentiment==='Negative'?'score':'positive-score'}">${row.score}</b></div>`).join(''):'<div class="detail-empty">Không có phản hồi mẫu khớp với phạm vi và bộ lọc này.</div>';
}
function renderUrgentRows(){
  const selectedScope=$('#scope').value;
  const rows=sampleFeedback.filter(row=>row.sentiment==='Negative'&&(selectedScope==='Tất cả'||row.course===selectedScope.slice(0,3)));
  $('#urgent-rows').innerHTML=rows.length?rows.map(row=>`<div class="urgent-row"><b>${row.id}</b><span class="tag">${row.course}</span><span>${row.text}</span><span class="topic-tag">${row.topic}</span><b class="score">${row.score}</b>›</div>`).join(''):'<p class="chart-note">Không có feedback âm tính mẫu trong phạm vi này.</p>';
}
function setAggregateBreakdown(available){
  const kpiIds=['#kpi-positive','#kpi-negative','#kpi-topic','#kpi-english'];
  const noteIds=['#kpi-positive-note','#kpi-negative-note','#kpi-topic-note','#kpi-english-note'];
  if(available){
    ['58%','22%','Curriculum','34%'].forEach((value,i)=>$(kpiIds[i]).textContent=value);
    ['↑ +4,2%　1.882 feedback','↑ +1,8%　714 feedback','41% là negative','↑ +2,1%　1.103 feedback'].forEach((value,i)=>$(noteIds[i]).innerHTML=value.includes('%')&&i>1?value:`${value}`);
    $('#sentiment-donut').style.background='';
    $('#donut-total').textContent='3.245';
    $('#sentiment-subtitle').textContent='3.245 feedback đã phân tích';
    [['58%','1.882'],['20%','649'],['22%','714']].forEach((values,i)=>{const names=['positive','neutral','negative'];$('#legend-'+names[i]).textContent=values[0];$('#legend-'+names[i]+'-count').textContent=values[1]});
    $('#sentiment-note').hidden=true;
    $('#topic-bars').hidden=false;document.querySelector('.topics .chart-legend').hidden=false;$('#topic-note').hidden=true;
    $('#trend-chart').hidden=false;$('#trend-note').hidden=true;
  }else{
    kpiIds.forEach((id,i)=>{$(id).textContent='—';$(noteIds[i]).textContent='Chưa có số liệu theo phạm vi này'});
    $('#sentiment-donut').style.background='conic-gradient(#c3c9d2 0 100%)';
    $('#donut-total').textContent=$('#kpi-total').textContent;
    $('#sentiment-subtitle').textContent='Tổng feedback trong phạm vi đã chọn';
    ['positive','neutral','negative'].forEach(name=>{$('#legend-'+name).textContent='—';$('#legend-'+name+'-count').textContent='Chưa có số liệu'});
    $('#sentiment-note').textContent='Chưa có phân bố sentiment theo phạm vi này.';$('#sentiment-note').hidden=false;
    $('#topic-bars').hidden=true;document.querySelector('.topics .chart-legend').hidden=true;$('#topic-note').textContent='Chưa có phân bố chủ đề × sentiment theo phạm vi này.';$('#topic-note').hidden=false;
    $('#trend-chart').hidden=true;$('#trend-note').textContent='Chưa có chuỗi sentiment theo thời gian của phạm vi này.';$('#trend-note').hidden=false;
  }
}
renderBars();renderWords();
let timer;
function toast(text){const t=$('#toast');t.textContent=text;t.classList.add('show');clearTimeout(timer);timer=setTimeout(()=>t.classList.remove('show'),2200)}
function applyFilters(){
  const scope=$('#scope').value,topic=$('#topic').value,sentiment=$('#sentiment').value,period=$('#period').value;
  const base=scopeTotals[scope]??scopeTotals['Tất cả'];
  const exactCount=topic==='Tất cả'&&sentiment==='Tất cả';
  const total=exactCount?base:'—';
  $('#scope-name').textContent=scope;
  $('#scope-label').innerHTML=`${scope}<br><small id="scope-count">${base.toLocaleString('vi-VN')} feedback</small>`;
  $('#topic-text').textContent=topic;$('#sentiment-text').textContent=sentiment;
  $('#kpi-total').textContent=$('#total-count').textContent=total.toLocaleString('vi-VN');
  $('#kpi-total-note').textContent=exactCount?'Feedback trong phạm vi':'Chưa có số liệu kết hợp bộ lọc';
  const overallBreakdown=scope==='Tất cả'&&exactCount;
  setAggregateBreakdown(overallBreakdown);
  if(!overallBreakdown&&exactCount)$('#donut-total').textContent=base.toLocaleString('vi-VN');
  const notes=[];
  if(!exactCount)notes.push('Dữ liệu mẫu chưa có số liệu kết hợp chủ đề và sentiment để tính tổng chính xác.');
  if(period!=='30 ngày gần nhất')notes.push('Dữ liệu mẫu chưa có ngày để lọc theo khoảng thời gian.');
  $('#filter-note').textContent=notes.join(' ');$('#filter-note').hidden=!notes.length;
  renderWords($('#search').value.trim());renderUrgentRows();
  if(!$('#alternate-view').hidden&&$('#page-title').textContent==='Feedback chi tiết')renderDetailRows();
}
$('#scope').addEventListener('change',()=>{applyFilters();closeMobileMenu()});['topic','sentiment'].forEach(id=>$('#'+id).addEventListener('change',applyFilters));$('#search').addEventListener('input',applyFilters);
$('#period').addEventListener('change',e=>{ $('#period-text').textContent=e.target.value;applyFilters(); });
$('#clear').addEventListener('click',()=>{$('#scope').value='Tất cả';$('#topic').value='Tất cả';$('#sentiment').value='Tất cả';$('#period').value='30 ngày gần nhất';$('#period-text').textContent='30 ngày gần nhất';$('#search').value='';applyFilters();toast('Đã xóa bộ lọc')});
$('#refresh').addEventListener('click',()=>{$('#clock').textContent=new Intl.DateTimeFormat('vi-VN',{hour:'2-digit',minute:'2-digit'}).format(new Date());toast('Dữ liệu đã được làm mới')});
$('#export').addEventListener('click',()=>{const csv='\ufeff'+[['Từ khóa','Số lượt'],...words].map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.download='aio-feedback-report.csv';a.click();URL.revokeObjectURL(a.href);toast('Đã xuất báo cáo CSV')});
$('#metric').addEventListener('click',e=>{const b=e.target.closest('[data-mode]');if(!b)return;$('#metric').querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));renderBars(b.dataset.mode)});
$('#time').addEventListener('click',e=>{const b=e.target.closest('[data-period]');if(!b)return;$('#time').querySelectorAll('button').forEach(x=>x.classList.toggle('on',x===b));const d=b.dataset.period==='month'?'M0 138 C40 130 60 90 100 112 S150 86 190 72 S250 110 295 78 S350 55 390 74 S450 36 500 46':'M0 120 C38 92 55 138 98 130 S150 62 188 88 S238 142 280 118 S333 133 370 96 S435 48 500 67';$('#curve').setAttribute('d',d);$('#area').setAttribute('d',d+' L500 175 L0 175Z')});
function exportCsv(){const csv='\ufeff'+[['Từ khóa','Số lượt'],...words].map(row=>row.map(v=>'"'+String(v).replaceAll('"','""')+'"').join(',')).join('\r\n');const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([csv],{type:'text/csv;charset=utf-8'}));a.download='aio-feedback-report.csv';a.click();URL.revokeObjectURL(a.href);toast('Đã tải báo cáo CSV')}
function showPage(page){
  closeMobileMenu();
  document.querySelectorAll('.nav button').forEach(n=>n.classList.toggle('active',n.dataset.page===page));
  document.querySelectorAll('.steps button').forEach(n=>n.classList.toggle('selected',n.dataset.page===page));
  $('#page-title').textContent=page;
  const isDashboard=page==='Dashboard';$('.dashboard-content').hidden=!isDashboard;$('#alternate-view').hidden=isDashboard;
  if(isDashboard)return;
  const view=$('#alternate-view');
  if(page==='Feedback chi tiết') view.innerHTML=`<section class="panel"><div class="panel-title"><div><h2>Feedback chi tiết</h2><small>Phạm vi: ${$('#scope').value}</small></div><button class="button" data-page="Dashboard">← Về Dashboard</button></div><div class="detail-table"><div class="detail-head"><b>Mã</b><b>Khóa học</b><b>Nội dung</b><b>Chủ đề</b><b>Sentiment</b></div><div id="detail-rows"></div></div></section>`;
  else if(page==='Import / Phân tích nhanh') view.innerHTML=`<section class="panel import-panel"><h2>Import / Phân tích nhanh</h2><p>Chọn file CSV có cột nội dung feedback để xem trước.</p><label class="file-picker">Chọn tệp CSV<input id="csv-file" type="file" accept=".csv,text/csv"></label><span id="file-name">Chưa chọn tệp</span><pre id="file-preview"></pre><button id="import-file" class="button green-button" disabled>Phân tích dữ liệu</button></section>`;
  else if(page==='Xuất báo cáo') view.innerHTML=`<section class="panel import-panel"><h2>Xuất báo cáo</h2><p>Tải danh sách từ khóa feedback tiêu cực ở định dạng CSV.</p><button class="button green-button" id="export-page">⇩　Tải báo cáo CSV</button></section>`;
  else if(page==='Quản lý') view.innerHTML=`<section class="panel import-panel"><h2>Quản lý</h2><p>Cấu hình hiển thị dashboard.</p><label class="setting"><input type="checkbox" checked> Hiện cảnh báo feedback cần xử lý gấp</label><label class="setting"><input type="checkbox" checked> Hiện xu hướng sentiment</label><button class="button green-button" id="save-settings">Lưu cài đặt</button></section>`;
  else view.innerHTML=`<section class="panel import-panel"><h2>${page}</h2><p>Màn hình này là bản xem trước trong prototype.</p><button class="button" data-page="Dashboard">← Về Dashboard</button></section>`;
  if(page==='Import / Phân tích nhanh'){
    $('#csv-file').addEventListener('change',e=>{const file=e.target.files[0];if(!file)return;$('#file-name').textContent=file.name;const reader=new FileReader();reader.onload=()=>{$('#file-preview').textContent=String(reader.result).split(/\r?\n/).slice(0,6).join('\n');$('#import-file').disabled=false};reader.readAsText(file,'utf-8')});
    $('#import-file').addEventListener('click',()=>toast('Đã phân tích file mẫu'));
  }
  $('#export-page')?.addEventListener('click',exportCsv);
  $('#save-settings')?.addEventListener('click',()=>toast('Đã lưu cài đặt'));
  view.querySelectorAll('[data-page]').forEach(button=>button.addEventListener('click',()=>showPage(button.dataset.page)));
  if(page==='Feedback chi tiết')renderDetailRows();
}
document.querySelectorAll('[data-page]').forEach(b=>b.addEventListener('click',()=>showPage(b.dataset.page)));
