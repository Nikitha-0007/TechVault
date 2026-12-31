const el=id=>document.getElementById(id)
async function api(path,data){
 const res=await fetch('/v1/'+path,data?{method:'POST',headers:{'Content-Type':'application/json','X-TechVault':'1'},body:JSON.stringify(data)}:{})
 if(res.status===401 && !el('login')) location.reload()
 const result=await res.json()
 if(!res.ok){
  const fallback={403:'Your account does not have permission for this action.',409:'The record changed. Reopen it and check the latest details.',429:'Too many attempts. Wait a moment before trying again.'}
  throw Error(typeof result.detail==='string'?result.detail:fallback[res.status]||'Check the required fields and try again.')
 }
 return result
}
let messageTimeout
function dismissNotice(){
 clearTimeout(messageTimeout)
 el('notice')?.remove()
}
function notice(title,body,kind='success',next,go){
 dismissNotice()
 const panel=node('aside'),icon=node('span',kind==='success'?'✓':kind==='error'?'!':'i')
 panel.id='notice';panel.className=kind
 icon.setAttribute('aria-hidden','true')
 const copy=node('div'),close=node('button','×')
 close.type='button';close.setAttribute('aria-label','Dismiss message');close.onclick=dismissNotice
 copy.setAttribute('role',kind==='error'?'alert':'status')
 copy.append(node('strong',title),node('p',body))
 if(next)copy.append(action(next,go))
 panel.append(icon,copy,close)
 const profile=el('profile')
 ;(profile?.open?profile:document.body).append(panel)
 if(kind!=='error'){
  const schedule=()=>{clearTimeout(messageTimeout);messageTimeout=setTimeout(()=>{if(!panel.matches(':hover,:focus-within'))dismissNotice()},8500)}
  schedule();panel.onmouseleave=panel.onfocusout=schedule
 }
}
function decision(title,explanation,accept,naming=false){
 return new Promise(resolve=>{
  const dialog=node('dialog'),form=node('form'),heading=node('h2',title)
  dialog.id='decision';heading.id='decisionTitle';dialog.setAttribute('aria-labelledby',heading.id)
  const description=node('p',explanation);description.id='decisionText';dialog.setAttribute('aria-describedby',description.id)
  form.append(node('small','TECHVAULT'),heading,description)
  let input
  if(naming){
   input=field(form,'Name');input.required=true;input.maxLength=80
   input.oninput=()=>input.setCustomValidity('')
  }
  const cancel=node('button','Cancel'),ok=node('button',accept)
  cancel.className='secondary';cancel.type='button';cancel.onclick=()=>dialog.close()
  ok.type='submit';ok.id='decisionAccept'
  form.append(group('decisionActions',cancel,ok));dialog.append(form)
  let answer=null
  form.onsubmit=e=>{
   e.preventDefault()
   if(input&&!input.value.trim()){input.setCustomValidity('Enter a name to continue.');input.reportValidity();return}
   answer=input?input.value.trim():true;dialog.close()
  }
  dialog.onclose=()=>{dialog.remove();resolve(answer)}
  document.body.append(dialog);dialog.showModal();(input||cancel).focus()
 })
}
function run(fn){return async event=>{
 event?.preventDefault()
 const button=event?.submitter||event?.currentTarget?.closest?.('button')
 if(button?.getAttribute('aria-busy')==='true')return
 if(event){dismissNotice();el('msg').textContent='';if(el('profileMsg'))el('profileMsg').textContent=''}
 button?.setAttribute('aria-busy','true')
 try{await fn(event)}catch(e){
  const reason=e.message==='Failed to fetch'?'Check that the TechVault terminal is running. Refresh the page to check your changes before trying again.':e.message
  if(event)notice('Something needs attention',reason,'error')
  else (el('profile')?.open?el('profileMsg'):el('msg')).textContent=reason
 }finally{button?.removeAttribute('aria-busy')}
}}
let email
function bind(id,fn){
 const form=el(id)
 if(form) form.onsubmit=run(()=>fn(Object.fromEntries(new FormData(form))))
}
bind('login',async data=>{
 const auth=await api('login',data)
 el('method').textContent=auth.method==='authenticator'?'Authenticator code':auth.method==='email'?'Code from your email':'Six-digit code from the local terminal'
 email=data.email
 el('loginHint').textContent='Complete verification to open your workspace.'
 el('login').reset()
 el('login').hidden=true
 el('verify').hidden=false
 el('verify').elements.code.focus()
})
bind('verify',async data=>{await api('verify',{email,...data});location.reload()})
if(el('out')) el('out').onclick=run(async()=>{await api('logout-all',{});location.replace('/')})
function empty(title,description){
 const div=node('div');div.className='empty'
 div.append(node('strong',title),node('span',description));return div
}
function identity(x,clickable=false){
 const item=clickable?action('',()=>openProfile(x.id)):node('div')
 item.className='identity'
 const avatar=node('span',displayName(x.name).trim().split(/\s+/).slice(0,2).map(v=>v[0]).join('').toUpperCase())
 avatar.className='avatar'
 const copy=node('span');copy.append(node('b',displayName(x.name)),node('em',x.email||x.source))
 item.append(avatar,copy);return item
}
function tag(label){const t=node('span',label);t.className='tag';return t}
function group(cls,...children){
 const div=node('div');div.className=cls;div.append(...children);return div
}
function scoreBadge(score){
 const t=tag(score==null?'ATS unscored':'ATS '+score+'/100')
 t.title='Résumé quality, independent of job suitability'
 return t
}
function renderRecent(rows){
 el('recent').replaceChildren(...rows.slice(0,4).map(x=>{
  const li=node('li');li.className='person';li.append(identity(x,true),tag(x.state));return li
 }))
 if(!rows.length)el('recent').append(empty('Your candidate bank is empty','New profiles will appear here.'))
}
let searchVersion=0
async function show({q='',archived=false,minimum=0}={}){
 const ticket=++searchVersion
 const rows=await api('candidates?q='+encodeURIComponent(q)+'&archived='+archived+'&minimum='+(minimum||0))
 if(ticket!==searchVersion)return
 if(!q&&!archived&&!Number(minimum))renderRecent(rows)
 el('count').textContent=rows.length?rows.length+' shown · newest 100 matches':'No candidates found.'
 const sort=el('bankOrder').value
 if(sort==='quality')rows.sort((a,b)=>(b.score??-1)-(a.score??-1))
 if(sort==='name')rows.sort((a,b)=>a.name.localeCompare(b.name))
 el('list').replaceChildren(...rows.map(x=>{
  const li=node('li');li.className='person'
  const info=node('span',[x.source,x.stack||'Unclassified'].filter(Boolean).join(' · '));info.className='meta'
  li.append(identity(x,true),info,scoreBadge(x.score),action('View profile · '+x.state,()=>openProfile(x.id)))
  return li
 }))
}
bind('search',async data=>{await show(data);el('count').scrollIntoView({block:'nearest'})})
if(el('bankOrder'))el('bankOrder').onchange=run(()=>show(Object.fromEntries(new FormData(el('search')))))
bind('add',async data=>{await api('candidates',data);el('add').reset();el('search').reset();el('add').closest('details').open=false;notice('Candidate added','Open the profile in Candidate bank to add notes or track a job application.');await show()})
if(el('list')) run(show)()
const queueGroup=status=>['queued','processing'].includes(status)?'busy':['failed','scanner unavailable','rejected','Parsing failed','Scanned resume: needs OCR'].includes(status)?'issues':status
let queueTimer,queueVersion=0
function filterQueue(){
 const category=el('queueFilter').value,query=el('queueQuery').value.trim().toLowerCase()
 const items=Array.from(el('history').children)
 for(const item of items)item.hidden=(category!=='all'&&category!==item.dataset.group)||!item.dataset.file.includes(query)
 const visible=items.filter(x=>!x.hidden).length
 el('queueStats').textContent=items.length?visible+' of '+items.length+' recent uploads · '+items.filter(x=>x.dataset.group==='review').length+' awaiting review':'No uploads yet. Select a résumé or ZIP to begin.'
}
function queueRow(row){
 const li=node('li'),line=node('div');line.className='row'
 li.dataset.file=row.filename.toLowerCase();li.dataset.group=queueGroup(row.status)
 const badge=tag(row.status);badge.dataset.state=row.status
 line.append(node('strong',row.filename),badge);li.append(line)
 if(row.result){
  if(row.result.automation){
   li.append(node('p',row.result.automation))
   if(row.status==='linked')li.append(action('Find in candidate bank',()=>{
    el('search').reset()
    el('search').elements.q.value=row.result.fields.find(x=>x.field==='email').value
    location.hash='bank'
   }))
  }
  if(row.result.fields){
   const summary=group('pills')
   for(const [key,label] of [['name','Name'],['company','Company'],['title','Designation']]){
    const f=row.result.fields.find(x=>x.field===key)
    const chip=tag(label+' - '+(f?.value||'Check manually'))
    chip.title=f?'Source line '+f.line+' ('+f.method+')':'No supported value found'
    summary.append(chip)
   }
   li.append(summary)
   if(row.result.fields.some(f=>f.method==='layout-v2'))li.append(node('small','Local model suggestion. Verify against the source before use.'))

   const details=node('details'),wrap=node('div'),grid=node('table'),head=node('tr')
   wrap.className='scroll'
   details.append(node('summary','Extracted fields · '+row.result.fields.length+' · '+(row.result.mode||'Review')))
   for(const heading of ['Field','Extracted value','Confidence','Source line'])head.append(node('th',heading))
   grid.append(head)
   for(const f of row.result.fields){
    const tr=node('tr')
    for(const v of [f.field.replaceAll('_',' '),f.value,f.confidence??'Review',f.line??'—'])tr.append(node('td',v))
    grid.append(tr)
   }
   wrap.append(grid);details.append(wrap);li.append(details)
  }else li.append(node('p',Object.entries(row.result).map(([k,v])=>k+' '+v).join(' · ')))
  if(row.result.quality)li.append(quality(row.result))
  if(row.status==='review')li.append(reviewForm(row))
 }
 if(['scanner unavailable','failed','Parsing failed','Scanned resume: needs OCR'].includes(row.status))li.append(action('Retry',async()=>{await api('uploads/'+row.id+'/retry',{});notice('Retry requested','Follow the file in the review queue.');await historyList()}))
 return li
}
async function historyList(){
 clearTimeout(queueTimer)
 const ticket=++queueVersion,rows=await api('uploads')
 if(ticket!==queueVersion)return
 const list=el('history'),prior=new Map(Array.from(list.children,x=>[x.dataset.id,x]))
 const keep=new Set()
 rows.forEach((row,index)=>{
  let item=prior.get(row.id)
  if(!item||item.dataset.status!==row.status){
   item=queueRow(row);item.dataset.id=row.id;item.dataset.status=row.status
  }
  keep.add(item)
  if(list.children[index]!==item)list.insertBefore(item,list.children[index]||null)
 })
 for(const item of prior.values())if(!keep.has(item))item.remove()
 filterQueue()
 if(rows.some(x=>queueGroup(x.status)==='busy')&&location.hash==='#uploads'){
  queueTimer=setTimeout(run(async()=>{if(!document.hidden&&location.hash==='#uploads')await historyList()}),4500)
 }
}
if(el('uploads')&&!el('uploads').hidden){
 el('refresh').onclick=run(async()=>{await historyList();notice('Queue refreshed',el('queueStats').textContent,'info')})
 run(historyList)()
 const automatic=el('autoProfile')
 if(automatic.hasAttribute('autoprofile'))automatic.disabled=true
 el('autoLabel').hidden=automatic.disabled
 if(!automatic.disabled)el('autoLabel').append(node('small','Clear names and emails go to Candidate bank after scanning. Possible matches and uncertain details stay here for review.'))
 const batch=el('batch'),picker=batch.elements.files,submit=batch.querySelector('button')
 function inspect(){
  const files=[...picker.files],total=files.reduce((n,f)=>n+f.size,0)
  const invalid=files.filter(f=>!f.size||!/.(txt|pdf|docx?|xlsx?|zip)$/i.test(f.name)||f.size>(/.(zip|xlsx?)$/i.test(f.name)?20:4)*1048576)
  submit.disabled=!!invalid.length
  el('manifest').replaceChildren()
  if(files.length)el('manifest').append(tag(files.length+' files · '+(total/1048576).toFixed(2)+' MiB'),action('Clear files',()=>{picker.value='';inspect()}))
  for(const f of invalid)el('manifest').append(node('p',f.name+' · Check the file type, size or empty contents.'))
 }
 picker.onchange=inspect
 for(const type of ['dragover','drop','dragleave'])batch.addEventListener(type,e=>{
  e.preventDefault();batch.classList.toggle('dragging',type==='dragover')
  if(type==='drop'&&!picker.disabled){picker.files=e.dataTransfer.files;inspect()}
 })
 bind('batch',async()=>{
  if(submit.disabled)return
  const files=Array.from(el('batch').elements.files.files)
  const headers={'X-TechVault':'1'}
  if(automatic.checked&&!automatic.disabled)headers['X-TechVault-Auto']='1'
  const results=[];let accepted=0
  const meter=el('uploadMeter')
  meter.hidden=false;meter.max=files.length;meter.value=0
  submit.disabled=picker.disabled=true;el('manifest').hidden=true
  for(const f of files){
   el('progress').textContent='Uploading '+(results.length+1)+' of '+files.length
   try{
    const res=await fetch('/v1/uploads?name='+encodeURIComponent(f.name),{method:'POST',headers,body:f})
    const body=await res.json()
    if(res.ok&&!['failed','rejected','scanner unavailable'].includes(body.status))accepted++
    results.push(f.name+' · '+(res.ok?body.status:body.detail))
   }catch{results.push(f.name+' · failed')}
   meter.value=results.length
  }
  el('queueFilter').value='all';el('queueQuery').value=''
  picker.disabled=false;picker.value='';inspect();el('manifest').hidden=false
  el('progress').textContent=results.join(' | ')
  notice(accepted+' of '+files.length+' uploads accepted',accepted===files.length?'Check Linked for completed profiles and Needs review for uncertain details.':'Check the file messages below. Retry only the files that failed.',accepted===files.length?'success':'error')
  await historyList()
 })
}
bind('forgot',async data=>{
 await api('forgot',data)
 el('accountStatus').textContent='If the account exists, a reset code has been requested. Codes expire after 15 minutes.'
})
bind('activate',async data=>{
 await api('activate',data)
 el('activate').reset()
 el('accountStatus').textContent='Password saved. Sign in above.'
})
for(const action of ['roles','invite']){
 bind(action,async data=>{
  await api(action,data)
  el('adminStatus').textContent=action==='roles'?'Role saved. Existing sessions for this role were revoked.':'Invitation requested.'
 })
}
if(el('out')){
 let active=false
 for(const event of ['pointerdown','keydown']) document.addEventListener(event,()=>{active=true})
 setInterval(run(async()=>{
  if(active){active=false;await api('refresh',{})}
 }),600000)
}

function node(tag,text){
 const element=document.createElement(tag)
 if(text!==undefined)element.textContent=text
 return element
}
function action(text,fn){
 const b=node('button',text)
 b.type='button'
 b.onclick=run(fn)
 return b
}
function field(parent,label,value='',tag='input'){
 const wrap=node('label',label)
 const input=node(tag)
 input.value=value
 wrap.append(input)
 parent.append(wrap)
 return input
}
function box(title,open=false){
 const d=node('details')
 d.open=open
 d.append(node('summary',title))
 const s=node('section')
 s.append(d)
 return {s,d}
}
function quality(resume){
 const q=resume.quality
 const {s,d}=box('ATS quality · '+q.total+'/100 · '+q.band+' · '+(resume.stack.primary||'Stack unknown'))
 d.append(node('p',q.version+' · Document quality only'))
 for(const [name,x] of Object.entries(q.parts)){
  d.append(node('strong',name+' '+x.points+'/'+x.maximum))
  const meter=node('progress')
  meter.max=x.maximum||1
  meter.value=x.points
  d.append(meter)
  for(const fix of x.fixes)d.append(node('p',fix))
 }
 return s
}
function reviewForm(row){
 const {s,d}=box('Review and link résumé')
 const read=k=>row.result.fields.find(x=>x.field===k)?.value||''
 const name=field(d,'Confirmed full name',read('name'))
 const emailInput=field(d,'Confirmed email',read('email'))
 d.append(action('Review candidate match',async()=>{
  const mail=emailInput.value.trim().toLowerCase()
  if(!mail&&!await decision('Continue without email?','This profile will need review. Check for duplicate names before you continue.','Continue'))return
  const matches=mail?await api('candidates?q='+encodeURIComponent(mail)):[]
  const found=matches.find(x=>x.email===mail)
  if(found&&found.name!==name.value.trim())throw Error('Name differs from the matching profile. Verify identity before linking.')
  if(!name.value.trim())throw Error('Enter the confirmed full name before linking this résumé.')
  if(!await decision(found?'Link to the existing profile?':'Create a candidate profile?',found?'Add this résumé as a new version for '+found.name+' ('+mail+'). Previous versions will remain available.':'Add '+name.value.trim()+(mail?' ('+mail+')':' without a verified email')+' to Candidate bank using these reviewed details.',found?'Link résumé':'Create profile'))return
  const result=await api('uploads/'+row.id+'/approve',{name:name.value,email:mail||null,incomplete:!mail,candidate:found?.id})
  await Promise.all([show(),historyList()])
  await openProfile(result.id)
  notice(found?'Résumé version linked':'Candidate profile created','Review skills and experience in Candidate 360 before shortlisting.')
 }))
 return s
}
if(el('closeProfile')){
 el('closeProfile').onclick=()=>el('profile').close()
 el('profile').addEventListener('close',()=>el('profile').querySelector('#notice')?.remove())
}
async function openProfile(id,version){
 const path='candidates/'+id
 const p=await api(path+(version?'?version='+version:''))
 const b=el('body')
 b.replaceChildren()
 el('profileMsg').textContent=''
 el('profileName').textContent=displayName(p.name)
 if(p.can_control&&p.editable){
  const link=node('a','Open complete editable profile')
  link.href='/database?candidate='+encodeURIComponent(id)
  b.append(link)
 }
 if(p.state==='Pending Review')b.append(node('strong','Needs review'))
 const r=p.resume
 if(r.instruction_warning)b.append(node('p','Review the original text. Instruction-like content was excluded from extraction.'))
 const facts={...Object.fromEntries((r.fields||[]).map(f=>[f.field,f.value])),...p.details.corrections}
 const headline=[facts.title||facts.current_title,facts.company||facts.current_company,facts.location||facts.current_location].filter(Boolean).join(' · ')
 const summary=group('portrait',identity(p),tag(p.state),tag(r.stack?.primary||'Unclassified'))
 b.append(summary)
 if(headline)b.append(node('h3',headline))
 b.append(node('small',[p.source,'Owner '+p.actor,new Date(p.created*1000).toLocaleDateString()].join(' · ')))
 const strengths=[...new Set((r.stack?.groups||[]).flatMap(g=>g.skills))]
 if(strengths.length)b.append(group('pills',...strengths.slice(0,12).map(tag)))
 if(r.quality)b.append(quality(r))
 else b.append(node('p','ATS unscored. Link a reviewed resume to calculate a score.'))
 const sections=['Overview','Contact information','Skills','Technology stack','Professional experience','Projects','Education','Certifications','Résumé versions','Recruitment','Job applications','Notes and communication','Activity history']
 const panels=sections.map((title,i)=>{
  const {s,d}=box(title,[0,3,8].includes(i))
  s.dataset.profileSection=title
  b.append(s)
  return d
 })
 for(const child of p.linked||[])panels[0].append(action('Linked history · '+child.email,()=>openProfile(child.id)))
 const corrections=p.details.corrections||{}
 panels[0].append(node('p','Tags · '+(p.details.tags||'None')),node('p','Consent · '+(p.details.consent||'Unknown')))
 panels[1].append(node('p',p.email||'Email unknown'))
 if(!p.email&&p.editable){
  const contact=field(panels[1],'Verified email')
  panels[1].append(action('Add verified email',async()=>{await api(path+'/contact',{email:contact.value.trim()});await openProfile(id);await show()}))
 }
 panels[3].append(node('p',r.stack?.primary||'Unclassified'))
 for(const g of r.stack?.groups||[])panels[3].append(node('p',g.label+' · '+g.skills.join(', ')))
 if(r.experience?.evidence.length){
  for(const [k,v] of Object.entries(r.experience.estimated_months))panels[4].append(node('p',k+' · '+v+' estimated months in dated roles'))
  panels[4].append(node('small',r.experience.evidence.map(x=>x.range+' (line '+x.line+')').join(' / ')))
 }
 if(r.stack)panels[3].append(node('small','Skill mentions only. Proficiency and duration require verification.'))
 for(const f of r.fields||[]){
  const k=f.field
  const i=/^project|responsibilities|^technologies/.test(k)?5:/certific/.test(k)?7:/degree|institution|year|specialization/.test(k)?6:/email|phone|github|linkedin|location|portfolio/.test(k)?1:/skill|tools|stack|languages|framework|cloud|database/.test(k)?2:/company|title|employment|experience|career|industry|domain/.test(k)?4:/name|summary/.test(k)?0:9
  const line=node('p',k.replaceAll('_',' ')+' · '+(corrections[k]||f.value))
  line.append(node('small',' · '+f.method+' · line '+f.line+(corrections[k]?' · original '+f.value:'')))
  panels[i].append(line)
 }
 for(const [k,v] of Object.entries(corrections))panels[0].append(node('p','Reviewed '+k+' · '+v))
 for(const v of p.versions){
  const line=node('p')
  line.append(action((v.version===p.selected?'Viewing ':'Show ')+'v'+v.version+' · '+v.filename,()=>openProfile(id,v.version)))
  if(p.editable){
   const a=node('a',' Download original')
   a.href='/v1/'+path+'/documents/'+v.version
   const preview=node('a',' PDF text preview')
   preview.href=a.href+'?preview_pdf=true'
   preview.target='_blank'
   preview.rel='noopener noreferrer'
   line.append(a,preview)
  }
  panels[8].append(line)
 }
 if(p.applications.length){
  panels[10].append(node('h3','Current stages'))
  for(const entry of p.applications)panels[10].append(node('p',entry.job+' - '+entry.stage))
  panels[10].append(node('h3','Stage history'))
 }
 for(const e of p.events){
  panels[12].append(node('p',new Date(e.created*1000).toLocaleString()+' · '+e.event+' · '+e.actor))
  if(e.event.startsWith('application.'))panels[10].append(node('p',e.body+' · '+e.event.slice(12)+' · '+new Date(e.created*1000).toLocaleString()))
  else if(e.body)panels[11].append(node('p',e.body))
 }
 if(p.editable){
  const job=field(panels[10],'Job reference')
  job.setAttribute('list','jobChoices')
  job.placeholder='Choose an open job or enter a reference'
  const stage=field(panels[10],'Application stage','','select')
  for(const v of ['Identified','Screening','Shortlisted','Submitted','Interview','Offer','Joined','Rejected','Closed'])stage.add(new Option(v,v))
  panels[10].append(action('Record stage change',async()=>{
   if(!job.value.trim())throw Error('Choose an open job or enter a job reference before recording the stage.')
   await api(path+'/applications',{job:job.value.trim(),stage:stage.value})
   await openProfile(id)
   notice('Stage recorded',stage.value+' is now in the job application history.')
   el('body').querySelectorAll('details').forEach(x=>{if(x.firstChild.textContent==='Job applications')x.open=true})
  }))
 }
 if(r.preview){
  const preview=node('details')
  const text=node('p',r.preview)
  text.style.whiteSpace='pre-wrap'
  preview.append(node('summary','Extracted text · first 12,000 characters'),text)
  panels[8].append(preview)
 }
 if(p.selected>1){
  const diff=node('div')
  panels[8].append(action('Compare with previous version',async()=>{
   const before=await api(path+'?version='+(p.selected-1))
   const items=doc=>new Set(doc.fields.map(f=>f.field+' · '+f.value))
   const a=items(before.resume),z=items(r)
   diff.replaceChildren(node('strong','Extraction changes'))
   for(const x of z)if(!a.has(x))diff.append(node('p','Added · '+x))
   for(const x of a)if(!z.has(x))diff.append(node('p','Removed · '+x))
   if(diff.children.length===1)diff.append(node('p','No field changes.'))
  }),diff)
 }
 for(const panel of panels)if(panel.children.length===1)panel.append(node('p','No information recorded.'))
 if(p.controls.blocked)b.prepend(node('p','Blacklisted - recruitment and export suspended'))
 if(p.can_control){
  const {s,d}=box('Candidate access')
  if(p.state==='Archived'){
   d.append(node('p','Permanent deletion removes the profile, notes and linked local resumes. Audit records, backups, source archives and workbook copies may remain.'))
   const confirmation=field(d,'Type DELETE '+p.name+' to confirm')
   d.append(action('Permanently delete archived profile',async()=>{
    await api('admin/'+path+'/delete',{revision:p.revision,confirmation:confirmation.value})
    el('profile').close()
    location.reload()
   }))
  }
  const reason=field(d,'Reason for change','')
  for(const [key,label] of [['bench',p.controls.bench?'Remove Bench assignment':'Assign to Bench'],['blocked',p.controls.blocked?'Remove blacklist restriction':'Blacklist candidate']]){
   d.append(action(label,async()=>{await api(path+'/controls',{...p.controls,[key]:!p.controls[key],reason:reason.value});await openProfile(id)}))
  }
  b.prepend(s)
 }
 if(p.can_update){
  const {s,d}=box('Update profile or add note')
  const state=field(d,'Status','','select')
  const consent=field(d,'Consent','','select')
  for(const v of p.states)state.add(new Option(v,v,false,v===p.state))
  for(const v of ['Unknown','Granted','Withdrawn'])consent.add(new Option(v,v,false,v===p.details.consent))
  const tags=field(d,'Tags',p.details.tags)
  const note=field(d,'New note','','textarea')
  const edits={}
  for(const key of new Set(['title','company','phone','location','primary_skills',...Object.keys(corrections),...(r.fields||[]).map(x=>x.field)])){
   if(!['email','name','skill','candidate_status'].includes(key))edits[key]=field(d,'Override '+key.replaceAll('_',' '),corrections[key])
  }
  d.append(action('Save profile',async()=>{
   const changes=Object.fromEntries(Object.entries(edits).filter(([,x])=>x.value.trim()).map(([k,x])=>[k,x.value.trim()]))
   await api(path,{state:state.value,consent:consent.value,note:note.value,tags:tags.value,corrections:changes,revision:p.revision})
   await openProfile(id)
   notice('Profile saved','Your changes are reflected in Candidate 360.')
   await show(Object.fromEntries(new FormData(el('search'))))
  }))
  b.prepend(s)
 }
 const jump=node('div');jump.className='jump';jump.setAttribute('role','group');jump.setAttribute('aria-label','Profile shortcuts')
 for(const [label,index] of [['Contact',1],['Skills & tools',2],['Experience',4],['Documents',8],['Applications',10],['Notes',11]]){
  const button=action(label,()=>{
   const target=panels[index]
   target.open=true
   target.querySelector('summary').focus({preventScroll:true})
   target.scrollIntoView({block:'start'})
  })
  jump.append(button)
 }
 b.prepend(jump)
 if(!el('profile').open)el('profile').showModal()
 el('profile').scrollTop=0
}
if(el('weights')&&!el('weights').closest('[hidden]')){
 run(async()=>{const saved=await api('quality-weights');for(const [k,v] of Object.entries(saved))el('weights').elements.namedItem(k).value=v})()
 for(const [k,v] of Object.entries({Format:25,Skills:20,Contact:15,Structure:15,Experience:15,Readability:10})){
  const input=field(el('weights'),k,v)
  input.type='number';input.name=k;input.min=0;input.max=100;input.required=true
 }
 el('weights').append(node('button','Apply to future résumés'))
 bind('weights',async data=>{await api('quality-weights',data);el('weightStatus').textContent='Saved for future processing.'})
}
if(el('overview')){
 let config,active,selected=new Set(),findVersion=0
 const pages={overview:['Recruitment overview','overview'],bank:['Candidate bank','addPanel','bankPanel'],discover:['Talent discovery','discover'],uploads:['Résumé intake','uploads'],operations:['Operations','operations'],settings:['Workspace settings'],guide:['Help center','guide'],dash:['Hiring dashboard','atsHost'],atsdb:['Candidate database','atsHost'],jobs:['Job requirements','atsHost'],matching:['Candidate matching','atsHost'],pipeline:['Recruitment pipeline','atsHost'],shortlist:['Shortlisted candidates','atsHost'],sourcing:['External sourcing','atsHost'],excel:['Excel workbook','atsHost'],system:['System status','atsHost']}
 const navLinks=Array.from(el('nav').querySelectorAll('a'))
 const help=[
 ['Search LinkedIn and Naukri','Choose Search sites next to a candidate search. Review keywords and location, then open LinkedIn People or a Google search of public profiles. For Naukri, copy the keywords and paste them into Resdex with your recruiter account. TechVault does not import external profiles.','discover'],
 ['Refine talent results','In Discovery, choose a stage, stack or location below the match count. Choose the active filter again to remove it. Select page adds the current results to your selection, up to 100 profiles.','discover'],
 ['Resume a shortlist','Select profiles in Discovery and choose Save shortlist. Reopen it from Overview to compare the saved profiles. Select a name in the comparison to open Candidate 360.','discover'],
 ['Find candidates by skill','In Discovery, try Python AND SQL. Use quotes for a phrase and NOT to exclude a term. Open Advanced filters to narrow by location, experience or stage. Clear filters to start again.','discover'],
 ['Compare or shortlist people','In Discovery, run a search, tick profiles and choose Compare selected. Save shortlist stores those selections for later. A new search clears the current selection.','discover'],
 ['Review and approval','Select a document or ZIP and upload for scanning. The queue updates while processing. Under Needs review, inspect the extracted fields and their source lines. Confirm the name and email before linking a version or creating a profile.','uploads'],
 ['Understand an ATS score','Open a profile and expand ATS quality to inspect each score component. This evaluates the document. Verify experience and proficiency separately with the candidate.','bank'],
 ['Resolve an upload issue','Filter the queue by Needs attention. Retry when the scanner is available. For a rejected file, check the format and size. Each résumé can be up to 4 MiB and the entire upload up to 20 MiB.','uploads'],
 ['Update an Excel tracker','Open Excel tracker under Operations. Select Preserve Leads format for the matching layout. Review differences, preview again after edits and approve the new copy. Keep the original file and leave external content disabled.','operations'],
 ['Export candidate details','In Discovery, select candidates and choose Export candidate details. Upload that separate worksheet in Excel tracker with Preserve Leads format unchecked. Only selected rows will sync.','discover','manage'],
 ['Manage job openings','Open Job requirements in Operations to add an opening or close one. Use a candidate profile to manage applications.','operations'],
 ['Use the local pilot','Start-TechVault.cmd opens the persistent pilot. Start-Review.cmd opens a temporary session with its own credentials and demo ZIP. Verification codes appear in the terminal. Do not share passwords or codes.','overview']
 ]
 function guides(){
  const q=el('guideQuery').value.toLowerCase().trim()
  const items=help.filter(([title,body,key,scope])=>((key!=='operations'&&scope!=='manage')||config?.can_manage)&&(key!=='uploads'||!el('uploads').hidden)&&(title+' '+body).toLowerCase().includes(q))
  el('guideAnswers').replaceChildren(...items.map(([title,body,key])=>{
   const d=node('details'),link=node('a','Open '+pages[key][0].toLowerCase()+' →')
   link.href='#'+key;d.open=!!q;d.append(node('summary',title),node('p',body),link);return d
  }))
  if(!items.length)el('guideAnswers').append(empty('No matching guides','Try a shorter search.'))
 }
 el('guideQuery').oninput=guides
 el('uploadShortcut').onclick=()=>{el('queueFilter').value='all';el('queueQuery').value='';filterQueue()}
 const closeMenu=()=>{el('rail').classList.remove('open');el('menu').setAttribute('aria-expanded','false')}
 el('menu').onclick=()=>{el('rail').classList.add('open');el('menu').setAttribute('aria-expanded','true')}
 document.addEventListener('click',e=>{if(!e.target.closest('#menu,#rail'))closeMenu()})
 document.addEventListener('keydown',e=>{if(e.key==='Escape')closeMenu()})
 el('today').textContent=new Intl.DateTimeFormat('en',{weekday:'long',day:'numeric',month:'long',year:'numeric'}).format(new Date())
 let ready=false
 function route(){
  let key=location.hash.slice(1)
  if(!Object.hasOwn(pages,key)||key==='operations'&&!config?.can_manage||key==='uploads'&&el('uploads').hidden)key='overview'
  {const shown=new Set(pages[key].slice(1));for(const group of Object.values(pages))for(const id of group.slice(1))el(id).classList.toggle('off',!shown.has(id))}
  document.querySelectorAll('.adminPanel').forEach(panel=>panel.classList.toggle('off',key!=='settings'))
  navLinks.forEach(a=>{if(a.hash==='#'+key){a.setAttribute('aria-current','page');el('crumb').textContent=a.textContent}else a.removeAttribute('aria-current')})
  el('pageTitle').textContent=pages[key][0]
  document.title=pages[key][0]+' | TechVault'
  closeMenu();window.scrollTo(0,0)
  if(!ready)return
  if(key==='overview')run(async()=>{await Promise.all([overview(),api('candidates?q=&archived=false&minimum=0').then(renderRecent)])})()
  if(key==='uploads')run(historyList)()
  if(key==='bank')run(()=>show(Object.fromEntries(new FormData(el('search')))))()
 }
 window.addEventListener('hashchange',route)
 navLinks.forEach(a=>a.addEventListener('click',closeMenu))
 route()
 const sites=el('siteSearch'),keywords=el('siteQuery'),place=el('siteLocation')
 const sources=[
  ['LinkedIn People','Search member profiles with these keywords.','in','https://www.linkedin.com/search/results/people/','keywords'],
  ['Naukri Resdex','Copy keywords above, sign in as a recruiter and paste into Resdex résumé search.','N','https://recruit.naukri.com/',null],
  ['Public profiles','Search Google across LinkedIn and Wellfound public profile pages.','G','https://www.google.com/search','q']
 ]
 const destinations=sources.map(([title,detail,icon,base,key])=>{
  const mark=node('span',icon),link=node('a')
  mark.setAttribute('aria-hidden','true')
  link.target='_blank';link.rel='noopener noreferrer';link.referrerPolicy='no-referrer'
  link.append(mark,group('siteDescription',node('strong',title),node('p',detail)),node('b','↗'))
  if(!key)link.href=base
  el('siteOptions').append(link)
  return {link,base,key}
 })
 function terms(){return [keywords.value.trim(),place.value.trim()].filter(Boolean).join(' ')}
 function updateSites(){
  const text=terms(),allowed=!!keywords.value.trim()&&keywords.value.length<=500
  el('siteTerms').textContent=text||'Enter a role, skill or name to start.'
  el('siteCopy').disabled=!allowed
  el('siteHint').textContent=keywords.value.length>500?'Shorten your keywords to 500 characters.':''
  for(const {link,base,key} of destinations){
   if(!key)continue
   if(!allowed){link.removeAttribute('href');link.setAttribute('aria-disabled','true');continue}
   const url=new URL(base)
   url.searchParams.set(key,key==='q'?'(site:linkedin.com/in/ OR site:wellfound.com/u/) '+text:text)
   link.href=url.href;link.removeAttribute('aria-disabled')
  }
 }
 for(const button of document.querySelectorAll('[data-sites]'))button.onclick=()=>{
  dismissNotice()
  const form=button.form
  keywords.value=form.elements.namedItem(form.id==='advanced'?'query':'q').value
  place.value=form.id==='advanced'?(form.elements.namedItem('location')?.value||''):''
  updateSites();sites.showModal();keywords.focus()
 }
 keywords.oninput=place.oninput=updateSites
 el('siteClose').onclick=()=>sites.close()
 sites.onclose=()=>{keywords.value=place.value='';updateSites()}
 el('siteCopy').onclick=async()=>{
  const value=terms()
  try{
   await navigator.clipboard.writeText(value)
   if(sites.open&&terms()===value)el('siteHint').textContent='Copied. Open Naukri Resdex and paste into the keyword field.'
  }catch{
   const range=document.createRange();range.selectNodeContents(el('siteTerms'))
   window.getSelection().removeAllRanges();window.getSelection().addRange(range)
   el('siteHint').textContent='Press Ctrl+C to copy the selected keywords.'
  }
 }
 bind('quickSearch',async data=>{
  el('search').reset();el('search').elements.q.value=data.q
  if(location.hash==='#bank')await show({q:data.q});else location.hash='bank'
 })
 el('queueFilter').onchange=filterQueue;el('queueQuery').oninput=filterQueue
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&location.hash==='#uploads'&&!el('uploads').hidden)run(historyList)()})
 function updateSelected(){
  el('compare').replaceChildren()
  el('pagePick').disabled=!el('matches').children.length
  el('pagePick').textContent=el('matches').querySelector('input:not(:checked)')?'Select page':'Deselect page'
  el('selectionCount').textContent=selected.size+' selected'}
 function clearSelected(){selected.clear();el('matches').querySelectorAll('input').forEach(i=>i.checked=false);updateSelected()}
 el('pagePick').onclick=run(()=>{
  const boxes=[...el('matches').querySelectorAll('input')]
  const on=boxes.some(x=>!x.checked)
  if(on&&selected.size+boxes.filter(x=>!x.checked).length>100)throw Error('Select up to 100 profiles at once.')
  boxes.forEach(x=>{x.checked=on;if(on)selected.add(x.value);else selected.delete(x.value)})
  updateSelected()
 })
 el('clearSelected').onclick=clearSelected
 el('clearFilters').onclick=run(async()=>{el('advanced').reset();clearSelected();await find(query())})
 function intake(category){
  el('queueFilter').value=category;el('queueQuery').value='';filterQueue();location.hash='uploads'
 }
 function stageSearch(state){
  el('advanced').reset();clearSelected()
  const input=el('filters').querySelector('[name=state]')
  if(input){input.value=state;input.closest('details').open=false}
  location.hash='discover';return find(query())
 }
 function task(label,handler){
  const b=action(label,handler);b.className='task';el('tasks').append(b)
 }
 function dashboard(cards,s,u){
  guides()
  el('role').textContent=config.role+' · '+document.body.dataset.mode
  const manager=config.can_manage,canUpload=!el('uploads').hidden
  const jobs=()=>{location.hash='operations';el('jobForm').closest('details').open=true}
  const stats=[['Active profiles',cards['Active profiles'],1,()=>stageSearch('')],['Available',cards.Available,2,()=>stageSearch('Available')]]
  if(canUpload)stats.push(['Awaiting review',cards['Awaiting review'],3,()=>intake('review')])
  else stats.push(['New profiles',cards.New,0,()=>stageSearch('New')])
  if(manager)stats.push(['Open jobs',cards['Open jobs'],4,jobs])
  else stats.push(['Archived',s.Archived||0,4,()=>stageSearch('Archived')])
  el('metrics').replaceChildren(...stats.map(([title,count,i,fn])=>{
   const b=action('',fn),icon=node('i')
   icon.append(navLinks[i].querySelector('svg').cloneNode(true));b.className='metric'
   b.append(node('span',title),node('strong',count),icon);return b
  }))
  const colors=['#0b917a','#7c63c9','#e4a044','#518ada','#d67370','#61788a']
  const entries=Object.entries(s).filter(([name])=>name!=='Archived').sort((a,b)=>b[1]-a[1])
  el('stages').replaceChildren(...entries.map(([name,n],i)=>{
   const b=action('',()=>stageSearch(name)),bar=node('progress')
   bar.value=n;bar.max=Math.max(1,cards['Active profiles']);bar.style.setProperty('--accent',colors[i%colors.length])
   b.className='bar';b.append(node('span',name),bar,node('b',n));return b
  }))
  if(!entries.length){
   const start=empty('No active profiles yet','Add a candidate or review a résumé to populate the pipeline.')
   if(canUpload)start.append(action('Open intake',()=>intake('all')))
   el('stages').append(start)
  }
  const total=Object.values(u).reduce((a,b)=>a+b,0)
  const parts=[['Linked',u.linked||0],['In review',u.review||0],['Processing',(u.processing||0)+(u.queued||0)],['ZIP expanded',u.expanded||0],['Issues',cards['Intake issues']]]
  const rest=total-parts.reduce((a,b)=>a+b[1],0)
  if(rest>0)parts.push(['Other',rest])
  const ring=node('div'),center=node('div'),legend=node('div'),stops=[]
  let from=0
  parts.forEach(([label,n],i)=>{
   const dot=node('i'),line=node('div')
   dot.style.background=colors[i];line.append(dot,node('span',label),node('b',n));legend.append(line)
   if(n){const to=from+100*n/total;stops.push(colors[i]+' '+from+'% '+to+'%');from=to}
  })
  ring.className='ring';legend.className='legend';ring.style.background=total?'conic-gradient('+stops.join(',')+')':'#e8eef2'
  center.append(node('b',total),node('span','Uploads'));ring.append(center)
  el('activity').replaceChildren(ring,legend)
  el('alerts').textContent=total?'':'No uploads yet.'
  el('tasks').replaceChildren()
  if(!el('addPanel').hidden)task('Add candidate',()=>{el('add').closest('details').open=true;location.hash='bank'})
  if(canUpload)task('Review uploads',()=>intake('review'))
  if(canUpload&&cards['Intake issues'])task('Resolve intake issues',()=>intake('issues'))
  if(manager)task('Sync an Excel file',()=>{el('workbook').closest('details').open=true;location.hash='operations'})
  else task('Find talent',()=>stageSearch(''))
  const shortcuts=config.items.slice(0,5).map((item,i)=>action(item.label,()=>{
   location.hash='discover';el('saved').children[i].click()
  }))
  el('resumeWork').replaceChildren(...shortcuts)
  el('resumeWork').parentElement.hidden=!shortcuts.length
  if(!ready){ready=true;if(location.hash&&location.hash!=='#overview')route()}
 }

 const counts=map=>Object.entries(map).map(([k,v])=>k+' '+v).join(' · ')
 const table=(rows,keys)=>{
  const wrap=node('div'),t=node('table'),head=node('tr')
  wrap.className='scroll'
  keys.forEach(k=>head.append(node('th',k)))
  t.append(head)
  for(const r of rows){
   const line=node('tr')
   for(const k of keys)line.append(node('td',typeof r[k]==='object'&&r[k]?JSON.stringify(r[k]):r[k]??'—'))
   t.append(line)
  }
  wrap.append(t)
  return wrap
 }
 const query=()=>{const f=el('advanced').elements;return {query:f.query.value,minimum:+f.minimum.value,order:f.order.value,filters:Object.fromEntries([...el('filters').querySelectorAll('input')].filter(x=>x.value.trim()).map(x=>[x.name,x.value.trim()])),offset:0}}
 async function overview(){
  config=await api('desk')
  const s=config.states,u=config.uploads
  const cards={'Active profiles':Object.entries(s).reduce((n,[k,v])=>n+(k==='Archived'?0:v),0),'New':s.New||0,'Available':s.Available||0,'Awaiting review':u.review||0,'Open jobs':config.jobs.filter(j=>j.state==='Open').length,'Intake issues':(u.failed||0)+(u.rejected||0)+(u['scanner unavailable']||0)}
  el('operations').hidden=el('opsLink').hidden=!config.can_manage
  el('intakeLink').hidden=el('uploads').hidden
  if(!el('filters').children.length)for(const k of config.filters)field(el('filters'),({actor:'Owner ID',current_ctc:'Current CTC',expected_ctc:'Expected CTC',state:'Stage'}[k]||k[0].toUpperCase()+k.slice(1).replaceAll('_',' '))).name=k
  el('jobChoices').replaceChildren(...config.jobs.filter(j=>j.state==='Open').map(j=>new Option(j.title,j.id)))
  el('saved').replaceChildren(...config.items.map(x=>action(x.kind+' · '+x.label,async()=>{
   if(x.kind==='search'){
    const f=el('advanced');f.reset();clearSelected()
    for(const [k,v] of Object.entries(x.value.filters))f.elements.namedItem(k).value=v
    for(const k of ['query','minimum','order'])f.elements.namedItem(k).value=x.value[k]
    f.querySelector('details').open=!!Object.keys(x.value.filters).length;await find(x.value)
   }else{
    clearSelected();selected=new Set(x.value)
    for(const box of el('matches').querySelectorAll('input'))box.checked=selected.has(box.value)
    updateSelected();await selection('compare')
   }
  })))
  dashboard(cards,s,u)
  el('jobList').replaceChildren(...config.jobs.map(j=>{
   const line=group('jobRow',node('strong',j.title),tag(j.state),node('code',j.id))
   if(j.state==='Open')line.append(action('Close job',async()=>{if(await decision('Close this job?',j.title+' will leave the open jobs list.','Close job')){await api('jobs?close='+j.id,{});notice('Job closed','The job is no longer suggested for new applications.');await overview()}}))
   return line
  }))
  el('actions').replaceChildren(action('Save search',()=>save('search')),action('Save shortlist',()=>save('shortlist')),action('Compare selected',()=>selection('compare')))
  if(config.can_report)el('actions').append(action('Download status report',()=>{location.href='/v1/report.xlsx'}))
  if(config.can_manage)el('actions').append(action('Export candidate details',()=>selection('companion')))
  if(config.can_export)for(const ext of ['csv','xlsx'])el('actions').append(action('Export '+ext.toUpperCase(),()=>selection(ext)))
 }
 function guideSelection(){
  const matches=el('matches').children.length
  notice('Select profiles first',matches?'Tick the box beside each candidate you want to include.':'Run a search, then select the profiles you want to compare, save or export.','info',matches?'Show profiles':'Go to search',()=>{
   if(matches)el('matches').querySelector('input').focus()
   else el('advanced').elements.query.focus()
  })
 }
 async function save(kind){
  if(kind==='shortlist'&&!selected.size)return guideSelection()
  const label=await decision('Save '+kind,kind==='search'?'Keep this query and its filters to run again from Discovery.':'Keep '+selected.size+' selected profiles together for later comparison.','Save '+kind,true)
  if(!label)return
  if(config.items.some(x=>x.label===label&&x.kind===kind)&&!await decision('Replace saved '+kind+'?','The previous contents of “'+label+'” will be replaced.','Replace'))return
  await api('save',{kind,label,query:kind==='search'?query():null,ids:kind==='shortlist'?[...selected]:[]})
  notice(kind==='search'?'Search saved':'Shortlist saved','Open “'+label+'” again from your saved items in Discovery.')
  await overview()
 }
 async function selection(mode){
  if(!selected.size)return guideSelection()
  const ids=[...selected]
  if(mode==='compare'){
   const rows=await api('selection/compare',{ids})
   if(ids.join()!==[...selected].join())return
   const grid=node('table')
   for(const k of ['name','title','company','location','total_experience','skills','stack','score','state','email']){
    const tr=node('tr');tr.append(node('th',k==='score'?'ATS quality':k.replaceAll('_',' ')))
    for(const x of rows){
     const cell=node('td')
     if(k==='name')cell.append(action(x.name,()=>openProfile(x.id)))
     else cell.textContent=x[k]===0?'0':x[k]||'—'
     tr.append(cell)
    }
    grid.append(tr)
   }
   el('compare').replaceChildren(node('h3','Compare profiles · '+rows.length),grid)
   el('compare').scrollIntoView()
   return
  }
  const res=await fetch('/v1/selection/'+mode,{method:'POST',headers:{'X-TechVault':'1','Content-Type':'application/json'},body:JSON.stringify({ids})})
  if(!res.ok)throw Error('Unable to export this selection. Check that you still have access to the selected profiles.')
  const url=URL.createObjectURL(await res.blob()),link=node('a')
  link.href=url;link.download=mode==='companion'?'candidate-details.xlsx':'candidates.'+mode;link.click();notice('Download requested',link.download+' · '+ids.length+' selected. Check your browser downloads.');setTimeout(()=>URL.revokeObjectURL(url),3000)
 }
 async function find(q){
  const request=++findVersion
  const r=await api('discover',q);if(request!==findVersion)return
  active=q
  const facets=el('facets')
  facets.replaceChildren(node('h3',r.total+' matches'))
  for(const [key,values] of Object.entries(r.facets)){
   const current=q.filters[key]
   const options=Object.entries(values).filter(([v])=>v!=='Unknown').slice(0,6)
   if(!current&&!options.length)continue
   const row=group('pills',node('small',key==='state'?'Stage':key))
   const refine=value=>{
    el('advanced').elements.namedItem(key).value=value
    return find(query())
   }
   if(current)row.append(action(current+' ×',()=>refine('')))
   else for(const [v,n] of options)row.append(action(v+' · '+n,()=>refine(v)))
   facets.append(row)
  }
  if(!r.total)facets.append(empty('No matching profiles','Try fewer skills, a broader location or a lower minimum quality score.'),action('Show all active profiles',()=>el('clearFilters').click()))
  el('matches').replaceChildren(...r.rows.map(x=>{
   const li=node('li'),label=node('label'),input=node('input')
   input.type='checkbox';input.checked=selected.has(x.id);input.value=x.id
   input.onchange=run(()=>{
    if(input.checked&&selected.size>=100){input.checked=false;throw Error('Select up to 100 profiles at once.')}
    if(input.checked)selected.add(x.id);else selected.delete(x.id);updateSelected()
   })
   label.append(input,node('strong',x.name))
   const heading=group('talentHead',label,tag(x.state),scoreBadge(x.score),action('Profile',()=>openProfile(x.id)))
   const info=[x.title,x.company,x.location,x.total_experience].filter(Boolean).join(' · ')
   li.className='talent';li.append(heading)
   if(info)li.append(node('p',info))
   const skills=[...new Set([x.stack||'Unclassified',...String(x.skills||'').split(/[,;|]/).map(k=>k.trim()).filter(Boolean)])]
   li.append(group('pills',...skills.slice(0,9).map(tag)))
   return li
  }))
  updateSelected()
  el('paging').replaceChildren()
  if(q.offset)el('paging').append(action('Previous',()=>find({...active,offset:q.offset-50})))
  if(q.offset+50<r.total)el('paging').append(action('Next',()=>find({...active,offset:q.offset+50})))
 }
 bind('advanced',async()=>{clearSelected();await find(query());el('facets').scrollIntoView({block:'center'})})
 bind('jobForm',async data=>{await api('jobs?title='+encodeURIComponent(data.title),{});el('jobForm').reset();notice('Job opened','Choose this job under Job applications in Candidate 360.');await overview()})
 async function pairs(){
  const r=await api('duplicates'),target=el('pairs')
  target.replaceChildren(node('p',r.matches.length+' suggestions · first 100'))
  if(!r.matches.length)target.append(empty('No possible duplicates found','No profiles need grouping in the current results.'))
  for(const x of r.matches){
   const card=node('section')
   card.append(node('strong',x.strength+' · '+x.signals.join(', ')),table([x.a,x.b],['name','email','phone','company','skills']))
   for(const k of ['a','b'])card.append(action('Keep '+x[k].email,async()=>{
    if(!await decision('Group these profiles?','Keep '+x[k].email+' visible in search. Both profile histories will remain available.','Group profiles'))return
    await api('merges',{origin:x[k==='a'?'b':'a'].id,keep:x[k].id,confirm:true})
    notice('Profiles grouped','Use Restore in Duplicate review to separate them again.')
    await Promise.all([pairs(),show(),overview()])
   }))
   target.append(card)
  }
  for(const x of r.merged)target.append(action('Restore '+x.name,async()=>{await api('unmerge/'+x.origin,{});await Promise.all([pairs(),show(),overview()])}))
 }
 el('reviewPairs').onclick=run(pairs)
 async function versions(){
  const books=await api('workbooks')
  el('files').replaceChildren(...books.map(b=>{
   const line=node('p',new Date(b.created*1000).toLocaleString()+' · '+(b.report?counts(b.report.counts):'Inspected'))
   for(const part of b.output?['source','output']:['source']){
    const a=node('a',part==='source'?'Original backup':'Updated copy');a.href='/v1/workbooks/'+b.id+'/'+part;line.append(a)
   }
   if(b.report)line.append(table(b.report.rows,['row','status','values']))
   return line
  }))
 }
 el('versions').onclick=run(async()=>{await versions();if(!el('files').children.length)el('files').append(empty('No workbook history yet','Scan a workbook to begin reviewing changes.'))})
 bind('workbook',async data=>{
  const stage=el('mapping'),approval=el('approval')
  stage.replaceChildren(node('p','Scanning…'));approval.replaceChildren()
  const res=await fetch('/v1/workbooks',{method:'POST',headers:{'X-TechVault':'1','X-Leads-Copy':data.preserve?'1':'0'},body:data.file})
  const book=await res.json();stage.replaceChildren()
  if(!res.ok)throw Error(book.detail)
  if(book.preserve){
   const path='workbooks/'+book.id
   stage.append(node('p',book.rows+' table rows · Match RName and unique email. Blanks are filled by default. Review occupied fields separately. No rows will be added. Links are retained. Keep external content disabled.'))
   const controls=node('div');controls.className='tiles';stage.append(controls)
   const choices=Object.entries(book.columns).map(([column,key])=>{
    const input=field(controls,column+' · '+(key==='phone'?'Contact (mobile)':key.replaceAll('_',' ')))
    input.type='checkbox';input.checked=key==='phone'
    return {column,key,input}
   })
   const review=field(controls,'Review existing skills, CTC, notice period and experience')
   review.type='checkbox'
   stage.append(node('p','Skills retain existing terms. Confirm newer values individually. Mobile and source are fill-only. For columns absent here, select candidates in search and choose Export candidate details.'))
   let revision=0,decisions={}
   controls.onchange=()=>{revision++;decisions={};approval.replaceChildren()}
   stage.append(action('Preview Leads copy',async()=>{
    const ticket=++revision
    const mapping=Object.fromEntries(choices.filter(c=>c.input.checked).map(c=>[c.column,c.key]))
    if(!Object.keys(mapping).length)throw Error('Select at least one field.')
    approval.replaceChildren(node('p','Checking matches…'))
    const result=await api(path+'/preview',{sheet:'Leads',header:1,direction:'preserve',mapping,review_existing:review.checked,resolutions:decisions})
    if(ticket!==revision||!controls.isConnected)return
    approval.replaceChildren(node('p',counts(result.counts)),table(result.rows,['row','status','values']))
    const reviewList=node('div')
    let proposals=0
    for(const item of result.rows)for(const d of item.proposals||[]){
     proposals++
     const label=item.row+' · '+d.field.replaceAll('_',' ')+' · '+d.existing+' → '+d.incoming
     const select=field(reviewList,label,'','select')
     select.add(new Option('Keep existing','keep'))
     select.add(new Option(d.field==='skills'?'Merge additional skills':'Confirm proposed value is newer','replace',false,d.choice==='replace'))
     select.onchange=()=>{
      if(select.value==='replace')decisions[d.token]='replace'
      else delete decisions[d.token]
      const commit=approval.querySelector('button')
      if(commit)commit.disabled=true
      approval.firstChild.textContent='Preview again to apply your choices before approval.'
     }
    }
    if(proposals)approval.append(node('p','Review each difference and preview again. Unselected values stay unchanged.'),reviewList)
    if(!result.counts.update){
     approval.append(node('p','No changes selected. Existing entries and conflicts stay unchanged.'))
     return
    }
    approval.append(action('Approve Leads copy',async()=>{
     if(!await decision('Create a reviewed copy?',counts(result.counts)+'. Only the reviewed updates will be applied. Your original workbook stays unchanged.','Create copy'))return
     const report=await api(path+'/commit?token='+result.token,{})
     notice('Excel review complete',counts(report.counts)+'. Open Workbook history to review the result.')
     if(!controls.isConnected)return
     stage.replaceChildren()
     approval.replaceChildren(node('p','Committed · '+counts(report.counts)))
     const link=node('a','Download reviewed Leads copy')
     link.href='/v1/'+path+'/output';approval.append(link)
     await versions()
    }))
   }))
   return
  }
  const sheet=field(stage,'Sheet','','select'),panel=node('div')
  book.sheets.forEach((x,i)=>sheet.add(new Option(x.sheet,i)))
  stage.append(panel)
  function map(){
   approval.replaceChildren()
   const x=book.sheets[+sheet.value]
   panel.replaceChildren(node('p',x.rows+' rows · '+x.formulas+' formulas'))
   const header=field(panel,'Header row',x.header);header.type='number'
   const direction=field(panel,'Operation','','select')
   if(!x.details)direction.add(new Option('Import into TechVault','import'))
   if(!book.legacy)direction.add(new Option(x.details?'Sync selected rows only':'Write a new copy from the bank','sync'))
   const cols=node('div');cols.className='tiles';panel.append(cols)
   const selects=x.headers.map((h,i)=>{
    const f=field(cols,(i+1)+' · '+h,'','select')
    f.add(new Option('Leave untouched',''))
    for(const k of book.fields)f.add(new Option(k,k,false,x.mapping[i+1]===k))
    return f
   })
   const path='workbooks/'+book.id
   let resolutions={}
   panel.oninput=()=>{approval.replaceChildren();resolutions={}}
   panel.append(action('Dry run',async()=>{
    const result=await api(path+'/preview',{resolutions,sheet:x.sheet,header:+header.value,direction:direction.value,mapping:Object.fromEntries(selects.map((f,i)=>[i+1,f.value]))})
    approval.replaceChildren(node('p',counts(result.counts)),table(result.rows,['row','status','values']),action('Approve non-conflicting changes',async()=>{
     if(!await decision('Apply reviewed changes?',counts(result.counts)+'. Conflicting rows will be skipped. Check the preview before applying.','Apply changes'))return
     const report=await api(path+'/commit?token='+result.token,{})
     notice('Excel review complete',counts(report.counts)+'. Open Workbook history to review the result.')
     approval.replaceChildren(node('p','Committed · '+counts(report.counts)))
     stage.replaceChildren()
     await Promise.all([versions(),show(),overview()])
    }))
    const choices=node('div')
    for(const item of result.rows)for(const [key,diff] of Object.entries(item.differences||{})){
     const label='Row '+item.row+' · '+key+' · existing '+diff.existing+' · proposed '+diff.incoming
     const choice=field(choices,label,'','select')
     choice.add(new Option('Skip this row',''))
     choice.add(new Option('Keep existing value','keep'))
     if(!['name','first_name','last_name','phone','linkedin','github','alternate_email','alternate_phone','degree','institution','graduation_year'].includes(key))choice.add(new Option(key==='match_email'?'Confirm identity and fill available email slot':'Use proposed value','replace'))
     choice.onchange=()=>{
      const id=item.row+':'+key
      if(choice.value)resolutions[id]=choice.value
      else delete resolutions[id]
      approval.querySelector('button').disabled=true
      approval.firstChild.textContent='Run another dry run before approving your choices.'
     }
    }
    approval.append(choices)
   }))
  }
  sheet.onchange=map;map()
 })
 el('auditLog').onclick=run(async()=>{
  const events=await api('admin/activity')
  const rows=events.map(x=>({...x,at:new Date(x.at*1000).toLocaleString()}))
  const keys=['at','role','action','actor','resource']
  el('auditRows').replaceChildren()
  const filter=field(el('auditRows'),'Filter loaded activity')
  const out=node('div');el('auditRows').append(out)
  filter.oninput=()=>{
   const visible=rows.filter(x=>keys.some(k=>String(x[k]??'').toLowerCase().includes(filter.value.toLowerCase().trim())))
   out.replaceChildren(node('p',visible.length+' of '+rows.length+' events'),table(visible,keys))
  }
  filter.oninput()
 })
 el('reloadDesk').onclick=run(async()=>{
  await Promise.all([overview(),api('candidates?q=&archived=false&minimum=0').then(renderRecent)])
  notice('Overview refreshed','Dashboard totals and recent profiles are up to date.','info')
 })
 run(overview)()
}
if(el('loadTax')){
 let revision
 el('loadTax').onclick=run(async()=>{
  const data=await api('taxonomy')
  revision=data.revision
  el('groups').value=Object.entries(data.stacks).map(([k,v])=>k+' = '+v.join(', ')).join('\n')
  el('aliases').value=Object.entries(data.aliases).map(([k,v])=>k+' = '+v).join('\n')
  el('taxEditor').hidden=false
 })
 el('saveTax').onclick=run(async()=>{
  function parseLines(id){
   const result=Object.create(null)
   for(const line of el(id).value.split('\n').filter(x=>x.trim())){
    const pair=line.split('=').map(x=>x.trim())
    if(pair.length!==2||!pair[0]||!pair[1]||pair[0] in result)throw Error('Use one unique label = value per line.')
    result[pair[0]]=id==='groups'?pair[1].split(',').map(x=>x.trim()):pair[1]
   }
   return result
  }
  const saved=await api('taxonomy',{revision,stacks:parseLines('groups'),aliases:parseLines('aliases')})
  revision=saved.revision
  el('taxResult').textContent='Saved revision '+revision
 })
}

if(el('partnerJobs')){
 const loadPartner=async()=>{
  const [company]=await api('vendors')
  const data=await api('partner')
  el('partnerJobs').replaceChildren(node('p',(company.company||company.email)+' - '+(company.agreement||'Pending')))
  el('partnerUpload').hidden=company.agreement!=='Active'
  for(const job of data.jobs)el('partnerJobs').append(node('p',job.title))
  el('partnerPeople').replaceChildren()
  for(const row of data.candidates){
   const section=node('section')
   const name=field(section,row.email||'Candidate name',row.name)
   name.readOnly=company.agreement!=='Active'
   if(!name.readOnly)section.append(action('Save name',async()=>{
    await api('partner/'+row.id+'/name',{name:name.value})
    await loadPartner()
   }))
   el('partnerPeople').append(section)
  }
 }
 bind('partnerUpload',async({file})=>{
  const res=await fetch('/v1/partner/upload?name='+encodeURIComponent(file.name),{method:'POST',headers:{'X-TechVault':'1'},body:file})
  if(!res.ok)throw Error('Submission unavailable. Check the agreement, file type and size.')
  el('receipt').textContent='Received for review.'
  el('partnerUpload').reset()
 })
 run(loadPartner)()
}
if(el('loadAccess')){
 const choose=(parent,label,choices,selected)=>{
  const input=field(parent,label,'','select')
  for(const [value,title] of choices)input.add(new Option(title,value,false,value===selected))
  return input
 }
 const loadAccess=async()=>{
  const desk=await api('desk')
  const list=el('assignmentList')
  list.replaceChildren()
  const admin=desk.role==='Admin'
  const save=async(path,body)=>{
   await api(path,body)
   el('accessResult').textContent='Saved. Refresh the overview to update counts.'
   await loadAccess()
  }
  const jobs=desk.jobs.filter(j=>j.state==='Open').map(j=>[j.id,j.title])
  if(admin){
   const team=box('Recruiter teams')
   for(const person of await api('admin/team')){
    const input=field(team.d,person.email,person.team||'')
    team.d.append(action('Save team',()=>save('admin/team/'+person.id,{team:input.value})))
   }
   list.append(team.s)
  }
  if(!['Admin','Recruiter','Management','Bench'].includes(desk.role))return
  const group=box('Vendor agreements')
  for(const vendor of await api('vendors')){
   const base='vendors/'+vendor.id
   group.d.append(node('h3',vendor.email))
   if(admin){
    const company=field(group.d,'Company',vendor.company||'')
    const status=choose(group.d,'Agreement',['Pending','Active','Expired'].map(v=>[v,v]),vendor.agreement)
    group.d.append(action('Save agreement',()=>save(base,{company:company.value,agreement:status.value})))
   }else group.d.append(node('p',(vendor.company||'Unassigned')+' - '+(vendor.agreement||'Pending')))
   if(desk.can_manage&&jobs.length&&vendor.agreement==='Active'){
    const job=choose(group.d,'Job',jobs)
    group.d.append(action('Assign job',()=>save(base+'/jobs/'+job.value,{})),action('Remove assignment',()=>save(base+'/jobs/'+job.value+'?remove=true',{})))
   }
  }
  list.append(group.s)
  const bench=box('Bench submissions')
  const people=new Map()
  for(const row of await api('bench')){
   people.set(row.id,row.name)
   if(!row.job)continue
   bench.d.append(node('p',row.name+' - '+(desk.jobs.find(j=>j.id===row.job)?.title||'Job')+' - '+row.stage))
   if((admin||desk.role==='Bench')&&row.stage==='Submitted'){
    for(const stage of ['Accepted','Declined','Withdrawn'])bench.d.append(action(stage,()=>save('bench/'+row.id,{job:row.job,stage})))
   }
  }
  if(people.size&&jobs.length&&desk.role!=='Management'){
   const person=choose(bench.d,'Candidate',people)
   const job=choose(bench.d,'Open job',jobs)
   bench.d.append(action('Submit candidate',()=>save('bench/'+person.value,{job:job.value,stage:'Submitted'})))
  }
  list.append(bench.s)
 }
 el('loadAccess').onclick=run(loadAccess)
}

function displayName(s){return !s||/^unverified applicant/i.test(s)?'Name not found':s}
