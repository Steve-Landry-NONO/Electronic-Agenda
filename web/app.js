'use strict';
const $ = (selector) => document.querySelector(selector);
const state = { csrf: '', data: { appointments: [], birthdays: [], notes: [] }, view: 'dashboard',
                month: new Date().getMonth(), year: new Date().getFullYear(), editor: null, reminders: new Map(), polling: false };
const labels = { dashboard: ['Vue d’ensemble', 'Votre temps, votre rythme.', 'Chaque rendez-vous et chaque moment important, au même endroit.'],
  appointments: ['Rendez-vous', 'Votre emploi du temps.', 'Organisez les prochaines étapes et ne manquez plus vos rendez-vous.'],
  birthdays: ['Anniversaires', 'Les dates qui comptent.', 'Une attention pour les personnes qui comptent dans votre vie.'],
  notes: ['Mes notes', 'Un espace pour vos idées.', 'Conservez vos pensées, listes et inspirations.'] };
const escapeHTML = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const dayString = (date) => `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
const localDate = (iso) => new Date(`${iso.slice(0,10)}T${iso.slice(11,16) || '00:00'}:00`);
const dateLong = (date) => date.toLocaleDateString('fr-FR', { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
const dateShort = (date) => date.toLocaleDateString('fr-FR', { day: 'numeric', month: 'short', year: 'numeric' });
const monthDay = (birthday) => { const [month, day] = birthday.month_day.split('-').map(Number);
  const year = new Date().getFullYear(); const leap = month === 2 && day === 29;
  const inYear = (y) => (leap && new Date(y, 1, 29).getMonth() !== 1) ? new Date(y, 2, 1) : new Date(y, month-1, day);
  const current = inYear(year); return current >= new Date(year, new Date().getMonth(), new Date().getDate()) ? current : inYear(year+1); };
function toast(message, error=false) { const el = $('#toast'); el.textContent = message; el.classList.toggle('error', error); el.classList.add('visible');
  clearTimeout(toast.timer); toast.timer = setTimeout(() => el.classList.remove('visible'), 4300); }
async function api(url, options={}) { const config = {credentials:'same-origin', ...options};
  config.headers = {'Content-Type':'application/json', ...(state.csrf ? {'X-CSRF-Token':state.csrf} : {}), ...(options.headers || {})};
  const response = await fetch(url, config); const result = await response.json();
  if (!response.ok) throw new Error(result.error || `Erreur ${response.status}`); return result; }
async function refresh() { state.data = await api('/api/data'); render(); }
function setView(view) { state.view = view; const [breadcrumb,title,description] = labels[view];
  $('#breadcrumb-name').textContent = breadcrumb; $('#page-title').textContent = title;
  $('#page-description').textContent = description; $('#page-eyebrow').textContent = view === 'dashboard' ? 'VOTRE TABLEAU DE BORD' : 'ELECTRONIC AGENDA';
  $('#add-primary').textContent = view === 'notes' ? '+ Nouvelle note' : '+ Nouvel événement';
  document.querySelectorAll('.view').forEach(el => {el.hidden = el.id !== `${view}-view`;});
  document.querySelectorAll('.nav-link').forEach(el => {el.classList.toggle('active', el.dataset.view === view);}); render(); }
function itemActions(type, item) { return `<div class="item-actions"><button class="mini-button" data-edit="${type}" data-id="${item.id}" aria-label="Modifier">Modifier</button><button class="mini-button danger" data-delete="${type}" data-id="${item.id}" aria-label="Supprimer">Supprimer</button></div>`; }
function empty(icon, title, description) { return `<div class="empty-state"><span>${icon}</span><strong>${title}</strong><p>${description}</p></div>`; }
function render() {
  const now = new Date(); const future = state.data.appointments.filter(a => localDate(a.starts_at) >= now);
  const birthdays = state.data.birthdays.filter(b => (monthDay(b)-now)/86400000 <= 30);
  $('#today-label').textContent = dateLong(now).replace(/^./, c => c.toUpperCase());
  $('#stat-appointments').textContent = future.length; $('#stat-birthdays').textContent = birthdays.length; $('#stat-notes').textContent = state.data.notes.length;
  $('#upcoming-list').innerHTML = future.length ? future.slice(0,4).map(a => appointmentItem(a)).join('') : empty('▦','Aucun rendez-vous à venir','Ajoutez votre premier rendez-vous pour commencer.');
  $('#appointment-list').innerHTML = state.data.appointments.length ? state.data.appointments.map(appointmentItem).join('') : empty('▦','Votre agenda est libre','Ajoutez un rendez-vous pour démarrer.');
  const orderedBirthdays = [...state.data.birthdays].sort((a,b) => monthDay(a)-monthDay(b));
  $('#birthday-list').innerHTML = orderedBirthdays.length ? orderedBirthdays.map(birthdayItem).join('') : empty('♡','Aucun anniversaire','Gardez les belles dates en mémoire.');
  $('#notes-grid').innerHTML = state.data.notes.length ? state.data.notes.map(noteItem).join('') : empty('▤','Aucune note pour le moment','Capturez votre première idée.');
  renderCalendar();
}
function appointmentItem(a) { const dt = localDate(a.starts_at); return `<article class="list-item"><div class="date-tile"><strong>${dt.getDate()}</strong><span>${dt.toLocaleDateString('fr-FR',{month:'short'}).replace('.','')}</span></div><div class="item-text"><strong>${escapeHTML(a.description)}</strong><small>◷ ${dateShort(dt)} · ${a.starts_at.slice(11,16)}</small></div>${itemActions('appointments',a)}</article>`; }
function birthdayItem(b) { const next = monthDay(b); return `<article class="list-item"><div class="date-tile peach"><strong>${next.getDate()}</strong><span>${next.toLocaleDateString('fr-FR',{month:'short'}).replace('.','')}</span></div><div class="item-text"><strong>${escapeHTML(b.name)}</strong><small>♡ Prochain anniversaire : ${dateShort(next)}</small></div>${itemActions('birthdays',b)}</article>`; }
function noteItem(n) { return `<article class="note-card"><div class="note-symbol">✎</div><h4>${escapeHTML(n.title)}</h4><p>${escapeHTML(n.content)}</p><div class="note-bottom"><small>${escapeHTML(n.created_at.slice(0,10))}</small>${itemActions('notes',n)}</div></article>`; }
function renderCalendar() { const month = state.month, year = state.year;
  const first = new Date(year, month, 1); const days = new Date(year,month+1,0).getDate();
  const leading = (first.getDay()+6)%7; const title = first.toLocaleDateString('fr-FR',{month:'long',year:'numeric'});
  const events = new Map(); state.data.appointments.forEach(a => { const key = a.starts_at.slice(0,10); events.set(key,(events.get(key)||0)+1); });
  let content = `<div class="calendar-head"><strong>${title.replace(/^./, c => c.toUpperCase())}</strong><div><button data-month="-1" aria-label="Mois précédent">‹</button><button data-month="1" aria-label="Mois suivant">›</button></div></div><div class="calendar-grid">`;
  for(const name of ['L','M','M','J','V','S','D']) content += `<div class="weekday">${name}</div>`;
  for(let i=0;i<leading;i++) content += `<div class="calendar-blank"></div>`;
  for(let day=1;day<=days;day++) { const key = `${year}-${String(month+1).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
    const today = key === dayString(new Date()); const active = events.has(key);
    content += `<button class="calendar-day ${today?'today':''} ${active?'has-event':''}" data-calendar-day="${key}" aria-label="${day} ${title}">${day}</button>`;
  }
  $('#dashboard-calendar').innerHTML = content + '</div><div class="calendar-legend"><i></i> Jour avec un rendez-vous</div>';
}
function modal(type, id=null, startingDate='') { const old = id === null ? null : state.data[type].find(e=>e.id===id);
  state.editor = {type,id}; const title = {appointments:'rendez-vous',birthdays:'anniversaire',notes:'note'}[type];
  $('#editor-title').textContent = `${old?'Modifier':'Ajouter'} ${type === 'notes' ? (old?'la':'une') : (old?'le':'un')} ${title}`;
  let fields = '';
  if(type === 'appointments') { const value = old?.starts_at || `${startingDate || dayString(new Date())}T09:00`;
    fields = `<label for="starts_at">Date et heure</label><input id="starts_at" name="starts_at" type="datetime-local" value="${escapeHTML(value)}" required><label for="description">Description</label><input id="description" name="description" maxlength="300" value="${escapeHTML(old?.description||'')}" required placeholder="Ex. Rendez-vous médical">`; }
  else if(type === 'birthdays') { const date = old?.month_day || '01-01'; const [month,day]=date.split('-');
    fields = `<label for="birth-day">Date de naissance (jour et mois)</label><div class="date-pair"><input id="birth-day" name="birth-day" type="number" placeholder="Jour" min="1" max="31" value="${old?Number(day):''}" required><select id="birth-month" name="birth-month" aria-label="Mois de naissance" required>${Array.from({length:12},(_,i)=>`<option value="${String(i+1).padStart(2,'0')}" ${Number(month)===i+1?'selected':''}>${new Date(2000,i,1).toLocaleDateString('fr-FR',{month:'long'})}</option>`).join('')}</select></div><label for="name">Nom</label><input id="name" name="name" maxlength="120" value="${escapeHTML(old?.name||'')}" required placeholder="Ex. Marie">`; }
  else { fields = `<label for="title">Titre</label><input id="title" name="title" maxlength="150" required value="${escapeHTML(old?.title||'')}" placeholder="Ex. Liste de courses"><label for="content">Votre note</label><textarea id="content" name="content" maxlength="10000" rows="6" required placeholder="Notez votre idée ici...">${escapeHTML(old?.content||'')}</textarea>`; }
  $('#editor-fields').innerHTML = fields; $('#editor-error').textContent = ''; $('#editor').showModal();
}
async function submitEditor(event) { event.preventDefault(); const {type,id} = state.editor;
  const form = $('#editor-form'); if(!form.reportValidity()) return;
  const formData = new FormData(form); let payload = Object.fromEntries(formData);
  if(type === 'birthdays') { payload = {month_day: `${payload['birth-month']}-${String(payload['birth-day']).padStart(2,'0')}`,name:payload.name}; }
  try { await api(`/api/${type}${id!==null?`/${id}`:''}`,{method:id!==null?'PATCH':'POST',body:JSON.stringify(payload)});
    $('#editor').close(); await refresh(); await pollReminders(); toast(id!==null?'Modification enregistrée.':'Élément ajouté avec succès.'); }
  catch(err) { $('#editor-error').textContent = err.message; }
}
async function remove(type,id) { const label = {appointments:'ce rendez-vous',birthdays:'cet anniversaire',notes:'cette note'}[type];
  if(!confirm(`Supprimer ${label} ? Cette action est définitive.`))return;
  try { await api(`/api/${type}/${id}`,{method:'DELETE'}); await refresh(); await pollReminders(); toast('Élément supprimé.'); }
  catch(err) { toast(err.message,true); }
}
function renderReminders() {
  const panel = $('#reminder-panel');
  panel.hidden = !state.reminders.size;
  $('#reminder-list').replaceChildren();
  for (const reminder of state.reminders.values()) {
    const row = document.createElement('div'); row.className = 'reminder-row';
    const copy = document.createElement('div');
    const title = document.createElement('strong'); title.textContent = reminder.title;
    const message = document.createElement('p'); message.textContent = reminder.message;
    copy.append(title,message);
    const button = document.createElement('button'); button.className = 'button subtle'; button.textContent = 'Lu';
    button.addEventListener('click', async () => {
      button.disabled = true;
      try {
        await api('/api/reminders/ack',{method:'POST',body:JSON.stringify({keys:[reminder.key]})});
        state.reminders.delete(reminder.key); renderReminders();
      } catch(err) { button.disabled = false; toast(err.message,true); }
    });
    row.append(copy,button); $('#reminder-list').append(row);
  }
}
async function pollReminders() {
  if (state.polling) return;
  state.polling = true;
  try {
    const result = await api('/api/reminders');
    const incoming = new Map(result.items.map(r=>[r.key,r]));
    for (const reminder of incoming.values()) {
      if (state.reminders.has(reminder.key)) continue;
      if ('Notification' in window && Notification.permission === 'granted') {
        try { new Notification(reminder.title,{body:reminder.message,tag:reminder.key}); }
        catch(err) { console.warn(err); }
      }
    }
    state.reminders = incoming; renderReminders();
  } catch(err) { console.warn('Rappels indisponibles',err); }
  finally { state.polling = false; }
}
async function initialize() { const session = await api('/api/session'); if (!session.authenticated) {
    $('#app-shell').hidden=true; $('#login-screen').hidden=false; return;
  }
  state.csrf=session.csrf; $('#login-screen').hidden=true; $('#app-shell').hidden=false;
  await refresh(); setView(state.view); await pollReminders();
}
$('#login-form').addEventListener('submit',async e=>{ e.preventDefault(); $('#login-error').textContent=''; try {
  const result=await api('/api/login',{method:'POST',body:JSON.stringify({password:$('#login-password').value})});
  state.csrf=result.csrf; $('#login-password').value=''; await initialize();
} catch(err) { $('#login-error').textContent=err.message; } });
$('#logout').addEventListener('click',async()=>{try{await api('/api/logout',{method:'POST',body:'{}'});state.csrf='';state.reminders.clear();renderReminders();await initialize();}catch(err){toast(err.message,true);}});
$('#add-primary').addEventListener('click',()=>modal(state.view==='notes'?'notes':state.view==='birthdays'?'birthdays':'appointments'));
$('.navigation').addEventListener('click',e=>{ const el=e.target.closest('[data-view]');if(el)setView(el.dataset.view); });
document.addEventListener('click',e=>{const nav=e.target.closest('[data-nav]');if(nav)setView(nav.dataset.nav);
 const add=e.target.closest('[data-add]');if(add)modal(add.dataset.add);
 const edit=e.target.closest('[data-edit]');if(edit)modal(edit.dataset.edit,Number(edit.dataset.id));
 const del=e.target.closest('[data-delete]');if(del)remove(del.dataset.delete,Number(del.dataset.id));
 const month=e.target.closest('[data-month]');if(month){const d=new Date(state.year,state.month+Number(month.dataset.month),1);state.month=d.getMonth();state.year=d.getFullYear();renderCalendar();}
 const day=e.target.closest('[data-calendar-day]');if(day)modal('appointments',null,day.dataset.calendarDay);
});
$('#close-editor').addEventListener('click',()=>$('#editor').close());
$('#cancel-editor').addEventListener('click',()=>$('#editor').close());
$('#editor-form').addEventListener('submit',submitEditor);
$('#enable-notifications').addEventListener('click',async()=>{if(!('Notification' in window)){toast('Votre navigateur ne prend pas en charge les notifications.',true);return;}
  const result=await Notification.requestPermission();toast(result==='granted'?'Notifications activées (navigateur ouvert).':'Notifications non autorisées.');});
initialize().catch(e=>{toast(`Impossible de démarrer : ${e.message}`,true);console.error(e);});
setInterval(()=>{if(state.csrf)pollReminders();},60000);
