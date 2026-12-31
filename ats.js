/* TechVault ATS pages. Every view calls the /v1/ats API; nothing here is mocked.
   All text goes in as text nodes; no HTML string sinks are used. */
(()=>{
const host=document.getElementById('atsHost')
if(!host)return
const KEYS=['dash','atsdb','jobs','matching','pipeline','shortlist','sourcing','excel','system']
let me={read:false,write:false,admin:false}
const ctx={job:null,run:null,compare:new Set()}
const ATS_STATUS_CLASS={'Connected':'ok','Available':'info','Authentication Required':'warn','Partner Access Required':'warn','Not Supported':'muted','Search Link Available':'info','Temporarily Unavailable':'bad'}

async function call(method,path,body,raw){
 const opt={method,headers:{}}
 if(method!=='GET')opt.headers['X-TechVault']='1'
 if(raw!==undefined){opt.body=raw}
 else if(body!==undefined){opt.headers['Content-Type']='application/json';opt.body=JSON.stringify(body)}
 const res=await fetch('/v1/ats/'+path,opt)
 if(res.status===401)location.reload()
 const type=res.headers.get('content-type')||''
 const data=type.includes('json')?await res.json():await res.blob()
 if(!res.ok){
  const d=data&&data.detail
  const msg=typeof d==='string'?d:Array.isArray(d)?d.map(x=>(x.loc||[]).slice(-1)+': '+x.msg).join('; '):res.status===403?'Your role does not allow this action.':res.status===429?'Too many requests. Try again shortly.':'The request could not be completed.'
  throw Error(msg)
 }
 return data
}
const get=p=>call('GET',p),post=(p,b)=>call('POST',p,b===undefined?{}:b),put=(p,b)=>call('PUT',p,b),del=p=>call('DELETE',p)

function h(tag,attrs,...kids){
 const e=document.createElement(tag)
 if(attrs&&typeof attrs==='object'&&!(attrs instanceof Node)&&!Array.isArray(attrs)){
  for(const [k,v] of Object.entries(attrs)){
   if(v===undefined||v===null||v===false)continue
   if(k==='class')e.className=v
   else if(k.startsWith('on'))e[k]=v
   else if(k==='value')e.value=v
   else e.setAttribute(k,v===true?'':v)
  }
 }else if(attrs!==undefined&&attrs!==null)kids.unshift(attrs)
 for(const k of kids.flat()){if(k===undefined||k===null||k===false)continue;e.append(k instanceof Node?k:document.createTextNode(String(k)))}
 return e
}
const fmt=ts=>ts?new Date(ts*1000).toLocaleString([], {dateStyle:'medium',timeStyle:'short'}):'—'
const day=ts=>ts?new Date(ts*1000).toLocaleDateString([], {dateStyle:'medium'}):'—'
const pct=n=>n===null||n===undefined?'—':Math.round(n)+'%'
const tags=(list,cls='')=>h('span',{class:'ats-tags'},(list||[]).map(t=>h('span',{class:'tag '+cls},t)))
const badge=(text,kind)=>h('span',{class:'ats-badge '+(kind||'info')},text)
const note=(text,kind='info')=>h('p',{class:'ats-note '+kind,role:kind==='bad'?'alert':'status'},text)
function toast(title,body,kind='success'){if(typeof notice==='function')notice(title,body,kind);else alert(title+': '+body)}
function guard(fn){return async ev=>{
 if(ev&&ev.preventDefault)ev.preventDefault()
 const b=ev&&(ev.submitter||ev.currentTarget)
 if(b&&b.getAttribute&&b.getAttribute('aria-busy')==='true')return
 b&&b.setAttribute&&b.setAttribute('aria-busy','true')
 try{await fn(ev)}catch(e){toast('Something needs attention',e.message==='Failed to fetch'?'The TechVault server is not reachable.':e.message,'error')}
 finally{b&&b.removeAttribute&&b.removeAttribute('aria-busy')}
}}
const btn=(text,fn,cls='secondary')=>h('button',{type:'button',class:cls,onclick:guard(fn)},text)
const field=(label,input)=>h('label',null,label,input)
const input=(name,attrs={})=>h('input',{name,...attrs})
const select=(name,options,value)=>{const s=h('select',{name},options.map(o=>{const [v,l]=Array.isArray(o)?o:[o,o];return h('option',{value:v,selected:String(v)===String(value)},l)}));return s}
const heading=(small,title,...extra)=>h('div',{class:'ats-head'},h('div',null,h('small',null,small),h('h2',null,title)),h('div',{class:'ats-actions'},extra))
const card=(...kids)=>h('div',{class:'ats-card'},kids)
function table(cols,rows,empty='Nothing to show yet.'){
 if(!rows.length)return h('p',{class:'empty'},empty)
 return h('div',{class:'scroll'},h('table',{class:'ats-table'},h('thead',null,h('tr',null,cols.map(c=>h('th',{scope:'col'},c.label)))),
  h('tbody',null,rows.map(r=>h('tr',null,cols.map(c=>h('td',null,c.render?c.render(r):r[c.key]??'—')))))))
}
function bar(v,label){
 const n=Math.max(0,Math.min(100,v||0))
 return h('span',{class:'ats-bar',title:label||pct(v)},h('i',{style:`width:${n}%`}),h('b',null,label||pct(v)))
}
function loading(){host.replaceChildren(h('p',{class:'empty',role:'status'},'Loading…'))}
function failure(e){host.replaceChildren(card(h('h2',null,'This page could not load'),note(e.message,'bad'),btn('Try again',()=>render())))}
function openCandidate(id){if(typeof openProfile==='function')openProfile(id);else toast('Profile','Open the candidate from the Candidate bank.','info')}
function go(key,extra){Object.assign(ctx,extra||{});location.hash='#'+key}

/* ---------- dashboard ---------- */
async function dash(){
 const d=await get('dashboard'),t=d.totals
 const metrics=[['Total candidates',t.candidates],['New this week',t.new_this_week],['Résumés processed',t.processed_resumes],['Processing failed',t.failed_resumes],['Active job requirements',t.active_jobs],['Shortlisted',t.shortlisted]]
 const max=Math.max(1,...Object.values(d.by_experience))
 const skillMax=Math.max(1,...d.top_skills.map(s=>s.candidates))
 host.replaceChildren(
  heading('HIRING DASHBOARD','Where recruitment stands today',btn('Refresh',render)),
  h('div',{class:'ats-metrics'},metrics.map(([l,v])=>h('div',{class:'ats-metric'},h('span',null,l),h('strong',null,v)))),
  h('div',{class:'ats-cols'},
   card(h('h3',null,'Candidates by experience'),h('div',{class:'ats-bars'},Object.entries(d.by_experience).map(([k,v])=>h('div',null,h('span',null,k==='unknown'?'Not stated':k+' yrs'),bar(v/max*100,String(v)))))),
   card(h('h3',null,'Candidates by skill'),d.top_skills.length?h('div',{class:'ats-bars'},d.top_skills.map(s=>h('div',null,h('span',null,s.skill),bar(s.candidates/skillMax*100,String(s.candidates))))):h('p',{class:'empty'},'No skills indexed yet.'))),
  h('div',{class:'ats-cols'},
   card(h('h3',null,'Recent uploads'),table([{label:'File',key:'filename'},{label:'Status',render:r=>badge(r.status,['review','linked','approved','expanded'].includes(r.status)?'ok':['queued','processing'].includes(r.status)?'info':'bad')},{label:'When',render:r=>fmt(r.created)}],d.recent_uploads,'No uploads yet.')),
   card(h('h3',null,'Recent recruitment activity'),table([{label:'Candidate',key:'name'},{label:'Moved to',key:'to_stage'},{label:'When',render:r=>fmt(r.created)}],d.recent_activity,'No pipeline activity yet.'))),
  h('div',{class:'ats-cols'},
   card(h('h3',null,'Pipeline stages'),Object.keys(d.pipeline).length?h('p',null,Object.entries(d.pipeline).map(([k,v])=>h('span',{class:'tag'},k+': '+v))):h('p',{class:'empty'},'No candidates are assigned to jobs yet.')),
   card(h('h3',null,'Master workbook sync'),h('p',null,Object.keys(d.excel_sync).length?Object.entries(d.excel_sync).map(([k,v])=>h('span',{class:'tag'},k+': '+v)):'No sync has run.'),h('a',{href:'#excel'},'Open Excel workbook →'))))
}

/* ---------- candidate database ---------- */
const dbState={page:1,size:25,sort:'updated',order:'desc',filters:{}}
async function atsdb(){
 const f=h('form',{class:'ats-filters',onsubmit:guard(()=>{dbState.filters=Object.fromEntries([...new FormData(f)].filter(([,v])=>v!==''));dbState.page=1;return load()})},
  field('Name or email',input('q',{type:'search',value:dbState.filters.q})),field('Phone',input('phone',{type:'search',value:dbState.filters.phone})),
  field('Skills (comma separated)',input('skill',{value:dbState.filters.skill})),field('Min experience',input('min_exp',{type:'number',min:0,step:0.5,value:dbState.filters.min_exp})),
  field('Max experience',input('max_exp',{type:'number',min:0,step:0.5,value:dbState.filters.max_exp})),field('Location',input('location',{value:dbState.filters.location})),
  field('Designation',input('title',{value:dbState.filters.title})),field('Company',input('company',{value:dbState.filters.company})),
  field('Education',select('education',[['','Any'],['diploma','Diploma or above'],['bachelor','Bachelor or above'],['master','Master or above'],['doctorate','Doctorate']],dbState.filters.education)),
  field('Availability (notice up to)',input('availability',{placeholder:'e.g. 30 days',value:dbState.filters.availability})),
  field('Employment type',input('employment_type',{value:dbState.filters.employment_type})),
  field('Recruitment status',input('stage',{placeholder:'e.g. Shortlisted',value:dbState.filters.stage})),
  h('div',{class:'ats-actions'},h('button',null,'Search'),btn('Clear filters',()=>{dbState.filters={};dbState.page=1;return atsdb()})))
 const out=h('div',null)
 host.replaceChildren(heading('CANDIDATE DATABASE','Search every uploaded candidate',me.admin?btn('Rebuild search index',async()=>{await post('index/rebuild');toast('Index rebuilt','Candidate search data was refreshed.');load()}):null),card(f),out)
 async function load(){
  const qs=new URLSearchParams({...dbState.filters,page:dbState.page,size:dbState.size,sort:dbState.sort,order:dbState.order})
  const r=await get('candidates?'+qs)
  const sortHead=(label,key)=>h('button',{type:'button',class:'link',onclick:guard(()=>{dbState.order=dbState.sort===key&&dbState.order==='asc'?'desc':'asc';dbState.sort=key;return load()})},label+(dbState.sort===key?(dbState.order==='asc'?' ▲':' ▼'):''))
  const pages=Math.max(1,Math.ceil(r.total/r.size))
  out.replaceChildren(
   h('p',{class:'ats-count'},`${r.total} candidate${r.total===1?'':'s'}`),
   r.items.length?h('div',{class:'scroll'},h('table',{class:'ats-table'},h('thead',null,h('tr',null,
     h('th',null,sortHead('Name','name')),h('th',null,'Email'),h('th',null,'Phone'),h('th',null,sortHead('Designation','title')),h('th',null,sortHead('Company','company')),h('th',null,sortHead('Experience','experience')),
     h('th',null,'Skills'),h('th',null,sortHead('Location','location')),h('th',null,'Education'),h('th',null,sortHead('Uploaded','updated')),h('th',null,'Processing'),h('th',null,'Status'),h('th',null,'Actions'))),
    h('tbody',null,r.items.map(c=>h('tr',null,
     h('td',null,h('button',{type:'button',class:'link',onclick:guard(()=>candidateDrawer(c.id))},c.name||'Name not found')),h('td',null,c.email||'—'),h('td',null,c.phone||'—'),h('td',null,c.title||'—'),h('td',null,c.company||'—'),
     h('td',null,c.experience===null||c.experience===undefined?'—':c.experience+' yrs'),h('td',null,tags(c.skills.slice(0,5))),h('td',null,c.location||'—'),h('td',null,c.education||'—'),h('td',null,day(c.uploaded)),
     h('td',null,badge(c.processing,['review','linked','approved','expanded','Processed'].includes(c.processing)?'ok':'info')),h('td',null,badge(c.recruitment,c.recruitment==='Shortlisted'?'ok':c.recruitment==='Rejected'?'bad':'info')),
     h('td',null,btn('Open',()=>candidateDrawer(c.id)))))))):h('p',{class:'empty'},'No candidates match these filters.'),
   h('div',{class:'ats-pager'},btn('← Previous',()=>{if(dbState.page>1){dbState.page--;return load()}}),h('span',null,`Page ${r.page} of ${pages}`),btn('Next →',()=>{if(dbState.page<pages){dbState.page++;return load()}}),
    h('label',null,'Rows ',(()=>{const s=select('size',[10,25,50,100],dbState.size);s.onchange=guard(()=>{dbState.size=+s.value;dbState.page=1;return load()});return s})())))
 }
 await load()
}

/* ---------- candidate drawer (ATS view of one candidate) ---------- */
async function candidateDrawer(id){
 const [a,jobs]=await Promise.all([get(`candidates/${id}/activity`),get('jobs')])
 let dlg=document.getElementById('atsDrawer')
 dlg?.remove()
 dlg=h('dialog',{id:'atsDrawer','aria-label':'Candidate recruitment record'})
 const note=h('textarea',{name:'body',rows:3,maxlength:4000,'aria-label':'Recruiter note'})
 const jobSel=select('job',jobs.filter(j=>!['Closed','Archived'].includes(j.status)).map(j=>[j.id,`${j.code} ${j.title}`]))
 dlg.append(h('button',{type:'button',class:'secondary',onclick:()=>dlg.close()},'Close'),h('h2',null,'Recruitment record'),
  btn('Open full candidate profile',()=>{dlg.close();openCandidate(id)}),
  h('h3',null,'Job associations'),a.jobs.length?table([{label:'Job',render:r=>`${r.code} ${r.title}`},{label:'Stage',key:'stage'},{label:'Updated',render:r=>fmt(r.updated)}],a.jobs):h('p',{class:'empty'},'Not assigned to any job.'),
  me.write&&jobs.length?h('div',{class:'ats-inline'},jobSel,btn('Assign to job',async()=>{await post(`jobs/${jobSel.value}/candidates`,{candidate:id});toast('Assigned','The candidate was added to the job pipeline.');dlg.close();candidateDrawer(id)})):null,
  h('h3',null,'Matching history'),a.matches.length?table([{label:'Job',key:'code'},{label:'Score',render:r=>bar(r.score)},{label:'Rank',key:'rank'},{label:'When',render:r=>fmt(r.created)}],a.matches):h('p',{class:'empty'},'This candidate has not appeared in a matching run.'),
  h('h3',null,'Recruiter notes'),a.notes.length?h('ul',{class:'ats-list'},a.notes.map(n=>h('li',null,h('span',null,n.body),h('small',null,fmt(n.created))))):h('p',{class:'empty'},'No notes yet.'),
  me.write?h('div',null,note,btn('Add note',async()=>{if(!note.value.trim())throw Error('Write a note first.');await post(`candidates/${id}/notes`,{body:note.value});toast('Note saved','Your note was added to the record.');dlg.close();candidateDrawer(id)},'primary')):null,
  h('h3',null,'Stage history'),a.events.length?table([{label:'Job',render:r=>(jobs.find(j=>j.id===r.job)||{}).code||'—'},{label:'From',render:r=>r.from_stage||'—'},{label:'To',key:'to_stage'},{label:'Note',render:r=>r.note||''},{label:'When',render:r=>fmt(r.created)}],a.events):h('p',{class:'empty'},'No stage changes recorded.'))
 document.body.append(dlg);dlg.showModal()
}

/* ---------- jobs ---------- */
const EDU=['','Bachelor\'s degree','Master\'s degree','Doctorate']
async function jobs(){
 const list=await get('jobs')
 const q=h('input',{type:'search',placeholder:'Search jobs',oninput:()=>draw()})
 const holder=h('div')
 function draw(){
  const text=q.value.toLowerCase()
  holder.replaceChildren(table([{label:'Job ID',key:'code'},{label:'Title',render:r=>h('button',{type:'button',class:'link',onclick:guard(()=>editor(r.id))},r.title)},{label:'Status',render:r=>badge(r.status,r.status==='Open'?'ok':'info')},
   {label:'Required skills',render:r=>tags(r.required_skills)},{label:'Candidates',key:'candidates'},{label:'Version',key:'version'},
   {label:'',render:r=>h('span',{class:'ats-actions'},btn('Find candidates',()=>go('matching',{job:r.id})),btn('External sourcing',()=>go('sourcing',{job:r.id})),btn('Pipeline',()=>go('pipeline',{job:r.id})))}],
   list.filter(j=>!text||(j.title+j.code).toLowerCase().includes(text)),'No job requirements yet. Create the first one above.'))
 }
 host.replaceChildren(heading('JOB REQUIREMENTS','Define what you are hiring for',me.write?btn('New job requirement',()=>editor(null),'primary'):null),card(q),holder)
 draw()
}
async function editor(id){
 const existing=id?await get('jobs/'+id):null
 const spec=existing?existing.spec:{title:'',description:'',required_skills:[],preferred_skills:[],required_certifications:[],preferred_certifications:[],preferred_location:[],responsibilities:[],competencies:[]}
 let info=h('div')
 const jd=h('textarea',{rows:7,placeholder:'Paste the full job description here, then choose Extract requirements.',maxlength:20000,'aria-label':'Job description text'},existing?'':'')
 const F={}
 const csv=(k,label,help)=>{F[k]=h('input',{value:(spec[k]||[]).join(', '),placeholder:help||''});return field(label,F[k])}
 const num=(k,label)=>{F[k]=h('input',{type:'number',min:0,step:0.5,value:spec[k]??''});return field(label,F[k])}
 F.title=h('input',{value:spec.title,required:true,maxlength:160});F.description=h('textarea',{rows:5,maxlength:20000},spec.description||'')
 F.required_education=select('re',EDU.map(x=>[x,x||'Not specified']),spec.required_education||'');F.preferred_education=select('pe',EDU.map(x=>[x,x||'Not specified']),spec.preferred_education||'')
 F.employment_type=select('et',['','Full-time','Part-time','Contract','Internship','Freelance'].map(x=>[x,x||'Not specified']),spec.employment_type||'')
 F.notice=h('input',{type:'number',min:0,max:365,value:spec.notice_period_max_days??''});F.additional=h('textarea',{rows:2,maxlength:4000},spec.additional||'');F.domain=h('input',{value:spec.domain||'',maxlength:120})
 F.salary_unit=h('input',{value:spec.salary_unit||'',placeholder:'LPA',maxlength:20})
 const status=select('status',['Draft','Open','On Hold','Closed','Archived'],existing?existing.status:'Open')
 const form=h('form',{class:'ats-form'},
  field('Job title *',F.title),field('Description',F.description),
  csv('required_skills','Required skills','Python, Django, PostgreSQL'),csv('preferred_skills','Preferred skills'),
  h('div',{class:'ats-row'},num('min_experience','Minimum experience (years)'),num('max_experience','Maximum experience (years)'),num('relevant_experience','Relevant experience (years)')),
  h('div',{class:'ats-row'},field('Required education',F.required_education),field('Preferred education',F.preferred_education),field('Employment type',F.employment_type)),
  csv('required_certifications','Required certifications'),csv('preferred_certifications','Preferred certifications'),csv('preferred_location','Preferred locations','bangalore, pune, remote'),
  h('div',{class:'ats-row'},field('Maximum notice period (days)',F.notice),num('salary_min','Salary minimum'),num('salary_max','Salary maximum'),field('Salary unit',F.salary_unit)),
  field('Domain',F.domain),csv('responsibilities','Responsibilities (comma separated)'),csv('competencies','Role-specific competencies'),field('Additional requirements',F.additional),
  existing?field('Status',status):null,
  h('div',{class:'ats-actions'},h('button',{class:'primary'},existing?'Save new version':'Create job'),btn('Cancel',jobs)))
 const lst=k=>F[k].value.split(',').map(x=>x.trim()).filter(Boolean),n=k=>F[k].value===''?null:Number(F[k].value)
 const read=()=>({title:F.title.value,description:F.description.value,required_skills:lst('required_skills'),preferred_skills:lst('preferred_skills'),min_experience:n('min_experience'),max_experience:n('max_experience'),relevant_experience:n('relevant_experience'),
  required_education:F.required_education.value||null,preferred_education:F.preferred_education.value||null,required_certifications:lst('required_certifications'),preferred_certifications:lst('preferred_certifications'),
  preferred_location:lst('preferred_location'),employment_type:F.employment_type.value||null,notice_period_max_days:F.notice.value===''?null:Number(F.notice.value),salary_min:n('salary_min'),salary_max:n('salary_max'),
  salary_unit:F.salary_unit.value||null,additional:F.additional.value,responsibilities:lst('responsibilities'),competencies:lst('competencies'),domain:F.domain.value||null})
 function fill(s){
  F.title.value=s.title||F.title.value;F.description.value=s.description||'';for(const k of ['required_skills','preferred_skills','required_certifications','preferred_certifications','preferred_location','responsibilities','competencies'])F[k].value=(s[k]||[]).join(', ')
  for(const k of ['min_experience','max_experience','relevant_experience','salary_min','salary_max'])F[k].value=s[k]??''
  F.required_education.value=s.required_education||'';F.preferred_education.value=s.preferred_education||'';F.employment_type.value=s.employment_type||'';F.notice.value=s.notice_period_max_days??'';F.salary_unit.value=s.salary_unit||'';F.domain.value=s.domain||''
 }
 form.onsubmit=guard(async()=>{
  const body=read()
  if(existing){const r=await put('jobs/'+id,{spec:body,base_version:existing.version});if(status.value!==existing.status)await post(`jobs/${id}/status`,{status:status.value});toast('Job updated',`Saved as version ${r.version}.`)}
  else{const r=await post('jobs',{spec:body,status:'Open'});toast('Job created',`${r.code} is open.`)}
  jobs()
 })
 const extract=btn('Extract requirements',async()=>{
  if(jd.value.trim().length<20)throw Error('Paste a job description first.')
  const r=await post('jobs/parse',{text:jd.value});fill(r.spec)
  info.replaceChildren(note(`Extracted with ${r.method==='rules+llm'?'rules and the local language model':'rules (local model not used)'}. Review every field before saving.`,r.warnings.length?'warn':'info'),...r.warnings.map(w=>note(w,'warn')))
 },'primary')
 const versions=existing?btn('Version history',async()=>{
  const v=await get(`jobs/${id}/versions`)
  info.replaceChildren(table([{label:'Version',key:'version'},{label:'Saved',render:r=>fmt(r.created)},{label:'Required skills',render:r=>tags(r.spec.required_skills)},{label:'Experience',render:r=>`${r.spec.min_experience??'—'}–${r.spec.max_experience??'—'}`}],v))
 }):null
 host.replaceChildren(heading('JOB REQUIREMENT',existing?`${existing.code} · version ${existing.version}`:'New job requirement',versions),
  me.write?card(h('h3',null,'Paste a job description'),jd,h('div',{class:'ats-actions'},extract),info):null,card(form))
}

/* ---------- matching ---------- */
async function jobPicker(onPick,value){
 const list=(await get('jobs')).filter(j=>!['Archived'].includes(j.status))
 if(!list.length)return null
 const s=select('job',list.map(j=>[j.id,`${j.code} · ${j.title} (${j.status})`]),value||ctx.job||list[0].id)
 s.onchange=()=>{ctx.job=s.value;onPick(s.value)}
 ctx.job=s.value
 return s
}
async function matching(){
 const out=h('div'),weightsBox=h('div')
 const picker=await jobPicker(()=>{})
 if(!picker){host.replaceChildren(heading('CANDIDATE MATCHING','Rank candidates against a job'),card(h('p',{class:'empty'},'Create a job requirement first.'),btn('Create job requirement',()=>go('jobs'),'primary')));return}
 const top=select('top',[[5,'Top 5'],[10,'Top 10'],[20,'Top 20'],[100,'Top 100'],[1000,'All matching (up to 1000)']],10)
 const min=h('input',{type:'range',min:0,max:100,step:5,value:0,'aria-label':'Minimum score'}),minOut=h('output',null,'0')
 min.oninput=()=>minOut.textContent=min.value
 const strict=h('input',{type:'checkbox'})
 async function showWeights(){
  const w=await get('weights')
  const inputs={}
  const f=h('form',{class:'ats-row'},Object.entries(w.labels).map(([k,l])=>{inputs[k]=h('input',{type:'number',min:0,max:1000,step:1,value:w.weights[k],disabled:!me.admin});return field(l+' %',inputs[k])}),
   me.admin?h('div',{class:'ats-actions'},h('button',{class:'primary'},'Save weights'),btn('Reset to defaults',async()=>{await put('weights',{weights:w.defaults});toast('Weights reset','Default weights restored.');showWeights()})):null)
  f.onsubmit=guard(async()=>{const r=await put('weights',{weights:Object.fromEntries(Object.entries(inputs).map(([k,i])=>[k,Number(i.value)]))});toast('Weights saved','Weights were normalised to 100%.');showWeights()})
  weightsBox.replaceChildren(h('details',null,h('summary',null,'Scoring weights'+(me.admin?' (administrators can edit)':'')),h('p',{class:'ats-note info'},'Weights are normalised to 100. Location and availability are informational unless given a weight.'),f))
 }
 async function run(){
  const r=await post(`jobs/${picker.value}/match`,{top:+top.value,min_score:+min.value,mandatory_only:strict.checked})
  ctx.run=r.run;ctx.compare.clear();show(r)
 }
 function show(r){
  const rows=r.results
  const selected=ctx.compare
  const cmp=h('div')
  out.replaceChildren(
   h('p',{class:'ats-count'},`${r.matching} of ${r.evaluated} candidates reach the threshold · ${rows.length} shown · ${r.ms} ms · algorithm ${r.algo} · embedder ${r.embedder}${r.semantic?'':' (lexical fallback, no semantic model)'}`),
   note('Scores are recommendations for human review. They are not hiring decisions.','info'),
   rows.length?h('div',{class:'scroll'},table([{label:'',render:x=>h('input',{type:'checkbox','aria-label':'Select '+(x.name||'candidate')+' for comparison',checked:selected.has(x.candidate),onchange:e=>e.target.checked?selected.add(x.candidate):selected.delete(x.candidate)})},
    {label:'#',key:'rank'},{label:'Candidate',render:x=>h('span',null,h('button',{type:'button',class:'link',onclick:guard(()=>openCandidate(x.candidate))},x.name||'Name not found'),h('br'),h('small',null,[x.title,x.company].filter(Boolean).join(' · ')))},
    {label:'Match',render:x=>bar(x.score,x.score.toFixed(1))},{label:'Mandatory',render:x=>badge(x.mandatory_ok?'Met / unverified':'Not met',x.mandatory_ok?'ok':'bad')},
    {label:'Matched skills',render:x=>tags(x.detail.matched.map(m=>m.skill+(m.via&&m.via!=='exact'?' ('+m.via.split(':')[0]+')':'')),'ok')},{label:'Missing required',render:x=>tags(x.detail.missing_required,'bad')},
    {label:'Experience',render:x=>x.experience===null||x.experience===undefined?'—':x.experience+' yrs'},
    {label:'',render:x=>h('span',{class:'ats-actions'},btn('Why this score',()=>explain(x,r)),me.write?btn('Shortlist',async()=>{await shortlist(picker.value,x.candidate);toast('Shortlisted',(x.name||'Candidate')+' was added to the shortlist.')}):null)}],rows)):h('p',{class:'empty'},'No candidates meet this threshold. Lower the minimum score or review the job requirements.'),
   rows.length?h('div',{class:'ats-actions'},btn('Compare selected',async()=>{if(selected.size<2||selected.size>5)throw Error('Select two to five candidates.');compare(cmp,picker.value,[...selected])}),me.write?btn('Export to Excel',()=>download(`jobs/${picker.value}/matches/export.xlsx?run=${r.run}`,'matches.xlsx')):null):null,cmp)
 }
 host.replaceChildren(heading('CANDIDATE MATCHING','Rank candidates against a job',btn('Edit job',()=>editor(picker.value))),
  card(h('div',{class:'ats-row'},field('Job',picker),field('Show',top),h('label',null,'Minimum score ',minOut,min),h('label',{class:'ats-check'},strict,' Only candidates who meet mandatory criteria'),
   me.write?h('div',{class:'ats-actions'},btn('Run matching',run,'primary')):note('Your role can view results but not run matching.','info')),weightsBox),out)
 await showWeights()
 const prior=await get(`jobs/${picker.value}/matches`).catch(()=>null)
 if(prior&&prior.run){show({...prior,matching:prior.results.length,returned:prior.results.length,semantic:prior.embedder.startsWith('minilm')});out.prepend(note('Showing the most recent run for this job.','info'))}
 else out.replaceChildren(h('p',{class:'empty'},'Choose a job and run matching to see ranked candidates.'))
 picker.addEventListener('change',()=>out.replaceChildren(h('p',{class:'empty'},'Run matching for this job.')))
}
async function shortlist(job,candidate){
 try{await post(`jobs/${job}/candidates`,{candidate,stage:'Shortlisted'})}
 catch(e){if(!/already assigned/.test(e.message))throw e;await post(`jobs/${job}/candidates/${candidate}/stage`,{stage:'Shortlisted'}).catch(x=>{if(!/already in this stage/.test(x.message))throw x})}
}
function explain(x,r){
 const d=x.detail
 let dlg=document.getElementById('atsWhy');dlg?.remove()
 dlg=h('dialog',{id:'atsWhy','aria-label':'Score explanation'},h('button',{type:'button',class:'secondary',onclick:()=>dlg.close()},'Close'),
  h('h2',null,`${x.name||'Candidate'} · ${x.score.toFixed(1)} / 100`),h('p',null,d.explanation),
  table([{label:'Category',render:c=>c.label},{label:'Weight',render:c=>c.weight+'%'},{label:'Score',render:c=>c.status==='scored'?bar(c.score):badge(c.status==='unknown'?'Not in profile':'Not requested','info')}],Object.values(d.categories)),
  h('h3',null,'Strengths'),h('ul',{class:'ats-list'},d.strengths.length?d.strengths.map(s=>h('li',null,s)):h('li',null,'None identified.')),
  h('h3',null,'Potential gaps'),h('ul',{class:'ats-list'},d.gaps.length?d.gaps.map(s=>h('li',null,s)):h('li',null,'None identified.')),
  d.additional.length?h('div',null,h('h3',null,'Additional relevant skills'),tags(d.additional)):null,
  d.missing_preferred.length?h('div',null,h('h3',null,'Missing preferred skills'),tags(d.missing_preferred)):null,
  h('h3',null,'Mandatory criteria'),h('p',null,Object.entries(d.mandatory).map(([k,v])=>badge(k+': '+(v===true?'met':v===false?'not met':'unverified'),v===true?'ok':v===false?'bad':'info'))),
  h('p',{class:'ats-note info'},`Coverage ${(d.coverage*100).toFixed(0)}% of requested criteria could be evaluated. Run ${r.run}, algorithm ${r.algo}.`),
  btn('Open candidate profile',()=>{dlg.close();openCandidate(x.candidate)}))
 document.body.append(dlg);dlg.showModal()
}
async function compare(target,job,ids){
 const r=await post('compare',{job,candidates:ids})
 const cats=Object.keys(r.results[0].detail.categories)
 target.replaceChildren(h('h3',null,'Comparison'),h('div',{class:'scroll'},h('table',{class:'ats-table'},h('thead',null,h('tr',null,h('th',null,''),r.results.map(x=>h('th',{scope:'col'},x.name||'Candidate')))),
  h('tbody',null,
   h('tr',null,h('th',{scope:'row'},'Overall'),r.results.map(x=>h('td',null,bar(x.score,x.score.toFixed(1))))),
   ...cats.map(k=>h('tr',null,h('th',{scope:'row'},r.results[0].detail.categories[k].label),r.results.map(x=>{const c=x.detail.categories[k];return h('td',null,c.status==='scored'?bar(c.score):h('small',null,c.status==='unknown'?'not in profile':'not requested'))}))),
   h('tr',null,h('th',{scope:'row'},'Matched skills'),r.results.map(x=>h('td',null,tags(x.detail.matched.map(m=>m.skill),'ok')))),
   h('tr',null,h('th',{scope:'row'},'Missing required'),r.results.map(x=>h('td',null,tags(x.detail.missing_required,'bad')))),
   h('tr',null,h('th',{scope:'row'},'Title'),r.results.map(x=>h('td',null,x.title||'—'))),
   h('tr',null,h('th',{scope:'row'},'Experience'),r.results.map(x=>h('td',null,x.experience??'—'))),
   h('tr',null,h('th',{scope:'row'},'Location'),r.results.map(x=>h('td',null,x.location||'—'))),
   h('tr',null,h('th',{scope:'row'},'Gaps'),r.results.map(x=>h('td',null,h('ul',{class:'ats-list'},x.detail.gaps.map(g=>h('li',null,g))))))))))
}
async function download(path,name){
 const res=await fetch('/v1/ats/'+path);if(!res.ok)throw Error('Download failed ('+res.status+').')
 const url=URL.createObjectURL(await res.blob());const a=h('a',{href:url,download:name});document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),2000)
}

/* ---------- pipeline & shortlist ---------- */
async function pipeline(){
 const picker=await jobPicker(()=>pipeline())
 if(!picker){host.replaceChildren(heading('RECRUITMENT PIPELINE','Track candidates through stages'),card(h('p',{class:'empty'},'Create a job requirement first.')));return}
 const b=await get(`jobs/${picker.value}/pipeline`)
 const cols=b.stages.map(stage=>h('section',{class:'ats-col'},h('h3',null,stage,h('small',null,' '+b.columns[stage].length)),
  b.columns[stage].length?b.columns[stage].map(c=>h('div',{class:'ats-cardlet'},h('button',{type:'button',class:'link',onclick:guard(()=>candidateDrawer(c.candidate))},c.name||'Candidate'),h('small',null,[c.title,c.company].filter(Boolean).join(' · ')),c.score!==null&&c.score!==undefined?bar(c.score,c.score.toFixed(0)):null,
   me.write?(()=>{const s=select('stage',b.stages,stage);s.setAttribute('aria-label','Move '+(c.name||'candidate'));s.onchange=guard(async()=>{await post(`jobs/${picker.value}/candidates/${c.candidate}/stage`,{stage:s.value});toast('Stage updated',`${c.name||'Candidate'} moved to ${s.value}.`);pipeline()});return s})():null)):h('p',{class:'empty'},'Empty')))
 const addId=h('input',{placeholder:'Candidate ID from the database',maxlength:60})
 host.replaceChildren(heading('RECRUITMENT PIPELINE','Track candidates through stages'),card(h('div',{class:'ats-row'},field('Job',picker),me.write?h('div',{class:'ats-inline'},addId,btn('Add candidate',async()=>{await post(`jobs/${picker.value}/candidates`,{candidate:addId.value.trim()});toast('Added','Candidate added to the pipeline.');pipeline()})):null)),
  h('div',{class:'ats-board'},cols))
 picker.onchange=guard(()=>{ctx.job=picker.value;return pipeline()})
}
async function shortlistPage(){
 const jobsList=await get('jobs'),picker=select('job',[['','All jobs'],...jobsList.map(j=>[j.id,`${j.code} · ${j.title}`])],'')
 const out=h('div')
 async function load(){
  const rows=await get('shortlist'+(picker.value?'?job='+picker.value:''))
  out.replaceChildren(table([{label:'Candidate',render:r=>h('button',{type:'button',class:'link',onclick:guard(()=>candidateDrawer(r.candidate))},r.name||'Candidate')},{label:'Email',key:'email'},{label:'Designation',key:'title'},{label:'Company',key:'company'},{label:'Experience',render:r=>r.exp_years??'—'},{label:'Job',render:r=>`${r.code} · ${r.job_title}`},{label:'Since',render:r=>fmt(r.updated)},
   {label:'',render:r=>me.write?h('span',{class:'ats-actions'},btn('Mark contacted',async()=>{await post(`jobs/${r.job}/candidates/${r.candidate}/stage`,{stage:'Contacted'});load()}),btn('Reject',async()=>{await post(`jobs/${r.job}/candidates/${r.candidate}/stage`,{stage:'Rejected'});load()})):''}],rows,'Nobody has been shortlisted yet. Shortlist candidates from the matching page.'))
 }
 picker.onchange=guard(load)
 host.replaceChildren(heading('SHORTLISTED CANDIDATES','People recruiters have shortlisted'),card(field('Job',picker)),out)
 await load()
}

/* ---------- external sourcing ---------- */
async function sourcing(){
 const picker=await jobPicker(()=>{})
 const plats=await get('sourcing/platforms')
 const out=h('div'),cfg=h('div')
 const manual=h('form',{class:'ats-form'},h('h3',null,'Import a profile manually'),note('Only record a profile if you have a lawful basis to do so, such as the candidate sharing it with you. Source and basis are stored with the record.','info'),
  field('Platform',select('platform',['linkedin','naukri','internshala','wellfound','referral','other'])),field('Profile URL (https) *',input('profile_url',{required:true,type:'url'})),field('Name *',input('name',{required:true,minlength:2})),
  field('Headline',input('headline')),field('Skills (comma separated)',input('skills')),field('Location',input('location')),field('Experience (years)',input('experience_years',{type:'number',min:0,step:0.5})),
  field('Email',input('email',{type:'email'})),field('Phone',input('phone')),field('Lawful basis / how you obtained this *',h('textarea',{name:'basis',rows:2,required:true,minlength:10,maxlength:500})),h('button',null,'Record external profile'))
 manual.onsubmit=guard(async()=>{
  const d=Object.fromEntries([...new FormData(manual)].filter(([,v])=>v!==''))
  d.skills=(d.skills||'').split(',').map(x=>x.trim()).filter(Boolean);if(d.experience_years)d.experience_years=Number(d.experience_years);if(picker)d.job=picker.value
  const r=await post('external/import',d);toast('Profile recorded',r.score!==null&&r.score!==undefined?`Match score ${r.score.toFixed(1)}.`:'Saved without a job score.');manual.reset();if(picker)loadStaged()
 })
 function platformCards(list){
  return h('div',{class:'ats-cards'},list.map(p=>h('div',{class:'ats-card'},h('h3',null,p.name,' ',badge(p.status,ATS_STATUS_CLASS[p.status])),h('p',null,p.detail),
   h('p',null,p.functional?badge('Functional integration','ok'):badge('Not an API integration — no results are fetched','info')),
   (p.links||[]).map(l=>h('a',{href:l.url,target:'_blank',rel:'noopener noreferrer',class:'button'},l.label+' ↗')))))
 }
 async function loadStaged(){
  if(!picker)return
  const r=await get(`jobs/${picker.value}/external`)
  const rows=r.results
  document.getElementById('atsStaged')?.replaceChildren(rows.length?table(stagedCols(),rows):h('p',{class:'empty'},'No external profiles have been retrieved or recorded for this job.'))
 }
 const stagedCols=()=>[{label:'Origin',render:r=>badge('EXTERNAL · '+r.source,'warn')},{label:'Name',render:r=>r.name||'(not provided)'},{label:'Headline',render:r=>r.headline||'—'},{label:'Skills',render:r=>tags((r.skills||[]).slice(0,6))},{label:'Experience',render:r=>r.experience??'—'},{label:'Location',render:r=>r.location||'—'},
  {label:'Match',render:r=>r.score===null||r.score===undefined?'—':bar(r.score,r.score.toFixed(0))},{label:'Source',render:r=>h('a',{href:r.profile_url,target:'_blank',rel:'noopener noreferrer'},'Original profile ↗')},
  {label:'Contact',render:r=>r.contact?[r.contact.email,r.contact.phone].filter(Boolean).join(' · '):'—'},
  {label:'',render:r=>r.imported_candidate||r.already_saved?badge('In database','ok'):me.write?h('span',{class:'ats-actions'},r.can_save?btn('Save to database',async()=>{const x=await post(`external/${r.id}/save`);toast('Saved','Profile saved as an internal candidate.');loadStaged()}):h('small',null,'Saving not enabled'),btn('Discard',async()=>{await del('external/'+r.id);loadStaged()})):''}]
 const run=btn('Search external sources',async()=>{
  const r=await post(`jobs/${picker.value}/external/search`,{limit:25})
  out.replaceChildren(card(h('h3',null,'Search criteria generated from the job'),h('p',null,h('b',null,'Keywords: '),r.criteria.keywords||'—'),h('p',null,h('b',null,'Boolean query: '),h('code',null,r.criteria.boolean||'—')),
    btn('Copy keywords',async()=>{await navigator.clipboard.writeText(r.criteria.keywords);toast('Copied','Keywords copied.')}),btn('Copy Boolean query',async()=>{await navigator.clipboard.writeText(r.criteria.boolean);toast('Copied','Boolean query copied.')})),
   platformCards(r.platforms),...r.errors.map(e=>note(`${e.platform}: ${e.message}`,'warn')),
   h('h3',null,'External results (not part of the internal database)'),h('div',{id:'atsStaged'},table(stagedCols(),r.results,'No external results. API connectors return results only when configured and permitted; otherwise use the search links and manual import.')))
 },'primary')
 const lic=plats.platforms.find(p=>p.id==='licensed_api')
 if(me.admin){
  const f=h('form',{class:'ats-form'},h('h3',null,'Licensed provider API (administrators)'),note('Connect only a provider your organization is licensed to query. The API key is stored encrypted and is never shown again. The contract is in docs/EXTERNAL_SOURCING.md.','info'),
   field('Label',input('label',{maxlength:60})),field('Base URL (https)',input('base_url',{type:'url',maxlength:300})),field('API key (leave blank to keep the current key)',input('api_key',{type:'password',autocomplete:'off'})),
   h('label',{class:'ats-check'},h('input',{type:'checkbox',name:'allow_save'}),' My licence allows saving returned profiles to our database'),h('label',{class:'ats-check'},h('input',{type:'checkbox',name:'enabled'}),' Enabled'),
   h('div',{class:'ats-actions'},h('button',{class:'primary'},'Save'),btn('Test connection',async()=>{const r=await post('sourcing/platforms/licensed_api/test');toast('Connection test',r.status+': '+r.detail,r.status==='Connected'?'success':'error')})))
  f.onsubmit=guard(async()=>{const d=Object.fromEntries(new FormData(f));const r=await put('sourcing/platforms/licensed_api',{label:d.label||'',base_url:d.base_url||'',api_key:d.api_key||null,allow_save:!!d.allow_save,enabled:!!d.enabled});toast('Saved',r.status+': '+r.detail)})
  cfg.append(card(f))
 }
 host.replaceChildren(heading('EXTERNAL SOURCING','Look beyond the internal database'),
  note('External candidates are always shown separately from internal candidates, with their source. TechVault never scrapes websites; unsupported platforms provide search guidance and manual import only.','info'),
  card(h('div',{class:'ats-row'},picker?field('Job',picker):h('p',{class:'empty'},'Create a job requirement first.'),picker&&me.write?h('div',{class:'ats-actions'},run):null)),
  out,h('h3',null,'Integration status'),platformCards(plats.platforms),cfg,me.write?card(manual):null,
  picker?h('div',null,h('h3',null,'Recorded external profiles for this job'),h('div',{id:'atsStaged'})):null)
 if(picker){picker.onchange=guard(()=>{ctx.job=picker.value;return loadStaged()});await loadStaged()}
}

/* ---------- Excel workbook ---------- */
async function excel(){
 const s=await get('excel')
 const parts=[heading('EXCEL WORKBOOK','Master candidate workbook')]
 if(me.admin){
  const file=h('input',{type:'file',accept:'.xlsx,.xls','aria-label':'Master workbook'})
  parts.push(card(h('h3',null,s.configured?'Replace the master workbook':'Configure the master workbook'),
   note('Upload your existing workbook. Its structure is kept; TechVault only appends new rows. The previous file stays in version history.','info'),file,
   h('div',{class:'ats-actions'},btn('Upload workbook',async()=>{const f=file.files[0];if(!f)throw Error('Choose a .xlsx or .xls file.');const r=await call('POST','excel/master?name='+encodeURIComponent(f.name),undefined,await f.arrayBuffer());toast('Workbook configured',`${r.headers.length} columns detected${r.converted_from_xls?' (converted from .xls)':''}. Review the column mapping.`);excel()},'primary'),
    btn('Create synthetic test workbook',async()=>{await post('excel/master/synthetic');toast('Synthetic workbook created','Replace it with your real workbook before relying on it.','info');excel()}))))
 }
 if(!s.configured){parts.push(card(h('p',{class:'empty'},'No master workbook is configured yet.')));host.replaceChildren(...parts);return}
 if(s.synthetic)parts.push(note('This is a SYNTHETIC test workbook. The final Excel integration is not complete until the real master workbook is uploaded and its column mapping is confirmed.','warn'))
 if(s.externally_modified)parts.push(note('The file was changed outside TechVault. Those edits are kept and snapshotted at the next sync.','warn'))
 parts.push(card(h('div',{class:'ats-metrics'},[['Synced',s.counts.synced],['Pending',s.counts.pending],['Duplicates skipped',s.counts.duplicate],['Failed',s.counts.failed]].map(([l,v])=>h('div',{class:'ats-metric'},h('span',null,l),h('strong',null,v)))),
  h('p',null,`File: ${s.name} · sheet "${s.sheet}" · header row ${s.header_row} · updated ${fmt(s.updated)}`),
  h('div',{class:'ats-actions'},me.write?btn('Sync now',async()=>{const r=await post('excel/sync');toast('Sync finished',`${r.appended} appended, ${r.duplicates} duplicates skipped, ${r.failed} failed.`,r.failed?'error':'success');excel()},'primary'):null,me.write?btn('Download workbook',()=>download('excel/download','master.xlsx')):null)))
 if(s.failures.length)parts.push(card(h('h3',null,'Failed syncs (retry with Sync now)'),table([{label:'Candidate',key:'candidate'},{label:'Reason',key:'error'},{label:'Attempts',key:'attempts'}],s.failures)))
 const selects={}
 const mapRows=Object.entries(s.mapping).map(([header,fieldName])=>{const sel=select(header,[['','— not mapped —'],...Object.entries(s.fields).map(([k,l])=>[k,l])],fieldName||'');sel.disabled=!me.admin;selects[header]=sel;return {header,sel}})
 parts.push(card(h('h3',null,'Column mapping'),h('p',null,'Choose which candidate field fills each workbook column. Map candidate ID, email or phone so duplicates can be detected.'),
  table([{label:'Workbook column',key:'header'},{label:'Candidate field',render:r=>r.sel}],mapRows),
  me.admin?btn('Save mapping',async()=>{await put('excel/mapping',{mapping:Object.fromEntries(Object.entries(selects).map(([k,v])=>[k,v.value||null]))});toast('Mapping saved','New syncs will use this mapping.');excel()},'primary'):null))
 if(me.admin){const v=await get('excel/versions');parts.push(card(h('h3',null,'Version history and backups'),table([{label:'Version',key:'version'},{label:'Reason',key:'reason'},{label:'When',render:r=>fmt(r.created)},{label:'Fingerprint',key:'sha'},{label:'',render:r=>h('span',{class:'ats-actions'},btn('Download',()=>download('excel/download?version='+r.version,'master-v'+r.version+'.xlsx')),btn('Restore',async()=>{if(!confirm('Restore version '+r.version+'? The current file is kept in history.'))return;await post('excel/restore/'+r.version);toast('Restored','Version '+r.version+' is now the master workbook.');excel()}))}],v)))}
 host.replaceChildren(...parts)
}

/* ---------- system ---------- */
async function system(){
 if(!me.admin){host.replaceChildren(card(h('p',{class:'empty'},'System status is available to administrators.')));return}
 const r=await fetch('/v1/system/status');if(!r.ok)throw Error('System status could not be read.');const d=await r.json()
 const k=Object.entries(d.components||{})
 host.replaceChildren(heading('SYSTEM STATUS','Health of the local services',btn('Refresh',render)),
  h('div',{class:'ats-cards'},k.map(([name,c])=>h('div',{class:'ats-card'},h('h3',null,name.replace('_',' ')),badge(c.status,['ready'].includes(c.status)?'ok':c.status==='disabled'?'info':'bad'),
   h('ul',{class:'ats-list'},Object.entries(c).filter(([x])=>x!=='status').map(([x,v])=>h('li',null,x+': '+(Array.isArray(v)?v.join(', '):v))))))),
  card(h('p',null,'Version '+d.version),h('p',null,'Users and invitations are managed under '),h('a',{href:'#settings'},'Settings →')))
}

const VIEWS={dash,atsdb,jobs,matching,pipeline,shortlist:shortlistPage,sourcing,excel,system}
async function render(){
 const key=location.hash.slice(1)
 if(!VIEWS[key])return
 if(!me.read){host.replaceChildren(card(h('p',{class:'empty'},'Your role does not include recruitment pages.')));return}
 loading()
 try{await VIEWS[key]()}catch(e){failure(e)}
}
window.addEventListener('hashchange',render)
;(async()=>{
 try{me=await get('session')}catch{me={read:false}}
 document.querySelectorAll('[data-ats]').forEach(a=>{a.hidden=!me.read||(a.dataset.ats==='system'&&!me.admin)})
 render()
})()
})()
