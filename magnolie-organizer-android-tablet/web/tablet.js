/* Android adapter, not an application fork. OrganizerTest is the existing shared core API. */
(() => {
  'use strict';
  const document = window.document;
  const supported = new Set(['bereit','speichern','beenden_bereit','beenden_abgebrochen',
    'drucken','ablage_kopieren','ablage_holen','tablet_import','tablet_export','tablet_export_ics',
    'feiertage','karte','mail','tablet_contact_website','tablet_notifications','tablet_about','tablet_replace','tablet_import_cancel','tablet_calendar_import_done','erinnerung_einrichten','tablet_loaded',
    'contributor_pruefen','mutations_snapshot','handbuch_oeffnen']);
  const contactCheckpointReasons = new Set(['pre-contact-merge', 'pre-contact', 'pre-contact-delete']);
  const davCommands = new Set(['baum_briefkasten_status','baum_briefkasten_speichern',
    'baum_briefkasten_pruefen','baum_dav_pruefen','dav_originale_ordner_pruefen','dav_originale_freigabe','eds_status','android_systemzugriff']);
  const davCallbacks = new Set(['baumBriefkastenStatus','baumBriefkastenGespeichert',
    'baumBriefkastenPruefung','baumDavPruefung','edsStatus']);
  for (const command of davCommands) supported.add(command);
  const rejected = new Set();
  let loaded = false, pendingAction = null, replacement = null, pendingCalendar = null, pendingCalendarExport = null;
  let pendingAttachment = null, pendingContactPhoto = null;
  let startupReminderPending = false;
  let calendarRepairDeclined = false;
  let session = null, revision = null, blocked = false;
  let statusTimer;
  let drawingFocus = null;
  let nativeBookPortrait;
  let automaticBookLayout = true, manualCompactBook = false;
  let refreshBookLayout;
  let bookTabOrder = [];
  let renderBookTabs;
  const tr = text => window.MagnolieI18n?.gettext(text) || text;
  function beta(index) {
    const lang = window.MagnolieI18n?.locale() || navigator.language;
    const code = /^zh/i.test(lang) ? 'zh_CN' : lang.split('-')[0];
    return (window.TabletStrings[code] || window.TabletStrings.en)[index];
  }
  function status(text, persistent = blocked) {
    const el = document.getElementById('tablet-status');
    if (!el) return;
    clearTimeout(statusTimer);
    el.parentElement.hidden = !text;
    el.textContent = text;
    if (text && !persistent) statusTimer = setTimeout(() => status(''), 8000);
  }
  function revealActiveTab(strip, selector) {
    const active = strip?.querySelector(selector);
    if (!active || strip.scrollWidth <= strip.clientWidth) return;
    const bounds = strip.getBoundingClientRect(), tab = active.getBoundingClientRect();
    if (tab.left < bounds.left) strip.scrollBy(tab.left - bounds.left, 0);
    else if (tab.right > bounds.right) strip.scrollBy(tab.right - bounds.right, 0);
  }
  let keyboardFrame = 0;
  function layoutKeyboardField() {
    cancelAnimationFrame(keyboardFrame);
    keyboardFrame = requestAnimationFrame(() => {
      const field = document.activeElement;
      const keyboard = document.body.classList.contains('tablet-keyboard');
      const wasWriting = document.body.classList.contains('tablet-keyboard-writing');
      document.body.classList.toggle('tablet-keyboard-writing', keyboard && !!field?.closest('.notiz-editor'));
      if ((keyboard || wasWriting) && field?.matches('textarea, input:not([type=button],[type=checkbox],[type=radio],[type=range],[type=color]), [contenteditable=true]')) {
        field.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});
      }
    });
  }
  const davNotice = 'Account setup and read-only discovery. Calendar/contact synchronization is not implemented.';
  let davFolder = null;
  let davGrant = null;
  const davRemoteComponents = path => path === '/' ? [] : path.replace(/^\/|\/$/g,'').split('/');
  function savedDavAccountVisible(form, account) {
    const text = selector => form.querySelector(selector)?.value?.trim() || '';
    return form.querySelector('#nextcloud-dav-an')?.checked === account.davAktiv &&
      text('#dav-konto-art') === account.kontoArt &&
      text('#briefkasten-url').replace(/\/+$/,'') === (account.url || '').replace(/\/+$/,'') &&
      text('#briefkasten-benutzer') === account.benutzer &&
      !(form.querySelector('#briefkasten-kennwort')?.value);
  }
  function renderDavFileFolder(form, account) {
    form.querySelector('#dav-file-folder-check')?.remove();
    if (!account?.davAktiv || !account.kennwortVorhanden || !/^[0-9a-f]{64}$/.test(account.revision || '')) {
      davFolder = null;
      return;
    }
    if (davFolder?.revision !== account.revision)
      davFolder = { revision: account.revision, path: '/', request: null, message: '' };
    const state = davFolder;
    const group = document.createElement('fieldset');
    group.id = 'dav-file-folder-check';
    const title = document.createElement('legend');
    title.textContent = tr('File WebDAV');
    const label = document.createElement('label');
    label.textContent = tr('Server folder');
    const input = document.createElement('input');
    input.type = 'text';
    input.value = state.path;
    input.maxLength = 4096;
    const result = document.createElement('p');
    result.setAttribute('role','status');
    result.textContent = state.message;
    const check = document.createElement('button');
    check.type = 'button';
    check.textContent = tr('Test connection');
    input.addEventListener('input',()=>{
      state.path = input.value;
      state.message = result.textContent = '';
      state.request = null;
      check.disabled = false;
    });
    check.disabled = !!state.request;
    check.addEventListener('click',()=>{
      if (!loaded || blocked || replacement || state !== davFolder || state.request) return;
      const path = input.value;
      if (!savedDavAccountVisible(form,account)) {
        state.message = result.textContent = tr('Save the DAV account changes first.');
        return;
      }
      if (!path) {
        state.message = result.textContent = tr('Enter the server folder, or / for the account root.');
        return;
      }
      const requestId = crypto.randomUUID();
      state.path = path;
      state.request = requestId;
      state.message = result.textContent = '';
      check.disabled = true;
      send({cmd:'dav_originale_ordner_pruefen',requestId,expectedRevision:state.revision,
        remote:davRemoteComponents(path)});
      setTimeout(()=>{
        if (state !== davFolder || state.request !== requestId) return;
        finishDavFileFolder({requestId,ok:false});
      },65000);
    });
    label.append(input);
    group.append(title,label,check,result);
    form.append(group);
  }
  function finishDavFileFolder(payload) {
    if (!loaded || blocked || replacement || !davFolder?.request || payload?.requestId !== davFolder.request) return;
    const verified = payload.ok === true && payload.verifiedCollection === true && payload.revision === davFolder.revision;
    davFolder.request = null;
    davFolder.message = verified ? tr('Server folder verified.') : tr('The DAV account operation failed.');
    const group = document.getElementById('dav-file-folder-check');
    if (group) {
      group.querySelector('button').disabled = false;
      group.querySelector('[role=status]').textContent = davFolder.message;
    }
  }
  function renderDavOriginalsGrants(form, account) {
    form.querySelector('#dav-file-folder-grants')?.remove();
    if (!account?.davAktiv || !account.kennwortVorhanden || !/^[0-9a-f]{64}$/.test(account.revision || '')) {
      davGrant = null;
      return;
    }
    if (davGrant?.revision !== account.revision)
      davGrant = { revision: account.revision, requestId: null, account };
    const state = davGrant;
    state.account = account;
    const group = document.createElement('fieldset');
    group.id = 'dav-file-folder-grants';
    const title = document.createElement('legend');
    title.textContent = tr('Photo and video originals');
    const notice = document.createElement('p');
    const uploadsAvailable = account.uploadJobsAvailable === true;
    const unavailable = tr('Folder permissions can be set up here. Original file transfer is not available yet.');
    notice.textContent = uploadsAvailable ? `${tr('Download from the DAV folder')}: ${unavailable}` : unavailable;
    const result = document.createElement('p');
    result.setAttribute('role','status');
    group.append(title,notice,result);
    for (const [lane, media, direction] of [
      ['photo_upload','Photos','Upload to the DAV folder'], ['photo_download','Photos','Download from the DAV folder'],
      ['video_upload','Videos','Upload to the DAV folder'], ['video_download','Videos','Download from the DAV folder']]) {
      const saved = account.originals?.[lane];
      const row = document.createElement('fieldset');
      row.dataset.lane = lane;
      const heading = document.createElement('legend');
      heading.textContent = `${tr(media)}: ${tr(direction)}`;
      const folderLabel = document.createElement('label');
      folderLabel.textContent = tr('Server folder');
      const folder = document.createElement('input');
      folder.type = 'text';
      folder.maxLength = 4096;
      folder.value = saved?.remote?.join('/') || '/';
      folderLabel.append(folder);
      const deletionsLabel = document.createElement('label');
      const deletions = document.createElement('input');
      deletions.type = 'checkbox';
      deletions.checked = saved?.delete === true;
      deletionsLabel.append(deletions,document.createTextNode(tr('Apply deletions in this direction')));
      const permission = document.createElement('p');
      if (saved) permission.textContent = saved.permissionCurrent ? tr('Folder selected') : tr('Folder access is unavailable.');
      const uploadState = document.createElement('p');
      uploadState.setAttribute('role','status');
      if (uploadsAvailable && lane.endsWith('_upload') && saved?.permissionCurrent === true && saved.uploadScheduled === true)
        uploadState.textContent = tr('Scheduled');
      const doAction = action => {
        if (!loaded || blocked || replacement || state !== davGrant || state.requestId) return;
        if (action === 'select' && !savedDavAccountVisible(form, account)) {
          result.textContent = tr('Save the DAV account changes first.');
          return;
        }
        if (action === 'select' && !folder.value) {
          result.textContent = tr('Enter the server folder, or / for the account root.');
          return;
        }
        state.requestId = crypto.randomUUID();
        result.textContent = '';
        group.disabled = true;
        send({cmd:'dav_originale_freigabe',requestId:state.requestId,expectedRevision:state.revision,lane,action,
          ...(action === 'select' ? {remote:davRemoteComponents(folder.value),delete:deletions.checked} : {})});
      };
      row.append(heading,folderLabel,deletionsLabel,permission,button(tr('Choose folder …'),()=>doAction('select')));
      if (uploadState.textContent) row.append(uploadState);
      if (saved) row.append(button(tr('Revoke'),()=>doAction('revoke')));
      group.append(row);
    }
    group.disabled = !!state.requestId;
    form.append(group);
  }
  function finishDavOriginalsGrant(payload) {
    if (!loaded || blocked || replacement || !davGrant?.requestId || payload?.requestId !== davGrant.requestId) return;
    davGrant.requestId = null;
    const group = document.getElementById('dav-file-folder-grants');
    if (group) group.disabled = false;
    if (payload.ok === true && payload.status) {
      window.App.baumBriefkastenStatus(payload.status);
      return;
    }
    if (group) {
      group.querySelector('[role=status]').textContent = payload.cancelled ? tr('Cancel') : tr('The DAV account operation failed.');
    }
    if (payload.fehlerCode === 'conflict' || payload.fehlerCode === 'file_tree_release_failed')
      send({cmd:'baum_briefkasten_status'});
  }
  let systemPermissions = {}, systemPending = null, systemSnapshot = {}, pendingSystemImport = null;
  let systemFocusReturn = '', systemNotice = '';
  const systemSelection = {contacts:'',events:''};
  function availableSystemSources(art) {
    const sources = art === 'contacts' ? (systemSnapshot.alleAdressbuecher || systemSnapshot.adressbuecher || []) :
      (systemSnapshot.alleKalender || systemSnapshot.kalender || []);
    const uidPattern = new RegExp('^android-'+art+':[0-9a-f]{64}$');
    return (Array.isArray(sources) ? sources : []).filter(source => source && uidPattern.test(source.uid) && !source.unavailable);
  }
  const systemDates = {from:new Date().toISOString().slice(0,10),to:new Date(Date.now()+89*86400000).toISOString().slice(0,10)};
  function systemText(key) {
    const lang = window.MagnolieI18n?.locale() || navigator.language;
    const code = /^zh/i.test(lang) ? 'zh_CN' : lang.split('-')[0];
    return (window.TabletSystemStrings[code] || window.TabletSystemStrings.en)[key];
  }
  function systemStatus(text) {
    systemNotice=text;status(text);
    const notice=document.getElementById('tablet-system-status');
    if (notice && notice.textContent!==text) notice.textContent=text;
  }
  function systemSourcesRendered(payload) {
    if (payload?.permissions && typeof payload.permissions==='object') systemPermissions={...payload.permissions};
    if (payload) systemSnapshot=payload;
    if (payload?.requestId===systemPending) systemPending=null;
    const root=document.getElementById('tablet-system-access');
    if (!root) {systemFocusReturn='';return;}
    // Refs #798: replacing a focused control drops browser focus onto BODY.
    // Keep the current operation reachable, but never reclaim focus from an
    // editor, another settings control or a modal opened during an async read.
    const focused=root.contains(document.activeElement);
    if (!focused) systemFocusReturn='';
    else if (document.activeElement!==root && document.activeElement.id!=='tablet-system-import-cancel')
      systemFocusReturn=document.activeElement.id;
    root.tabIndex=-1;root.setAttribute('role','group');root.setAttribute('aria-labelledby','tablet-system-access-title');
    // Refs #801: the toolbar is behind this modal. Keep its own live status in
    // the dialog, without replacing the live region during control updates.
    let controls=root.querySelector('#tablet-system-controls');
    if (!controls) {
      const heading=document.createElement('h3');heading.id='tablet-system-access-title';
      heading.className='tablet-system-heading';
      const notice=document.createElement('p');notice.id='tablet-system-status';
      notice.setAttribute('role','status');notice.setAttribute('aria-live','polite');notice.setAttribute('aria-atomic','true');
      controls=document.createElement('div');controls.id='tablet-system-controls';
      root.replaceChildren(heading,notice,controls);
    }
    root.querySelector('#tablet-system-access-title').textContent=systemText('title');
    const notice=root.querySelector('#tablet-system-status');
    if (notice.textContent!==systemNotice) notice.textContent=systemNotice;
    controls.textContent='';
    const explanation=document.createElement('p');explanation.textContent=systemText('copyNote');controls.append(explanation);
    for (const [art,label] of [['events','Calendars'],['contacts','Contacts']]) {
      const row=document.createElement('p');
      row.className='tablet-system-permission';
      const permissionButton=button(systemText('allowAccess')+': '+tr(label),()=>{
        if(systemPending || !loaded || blocked || replacement) return;
        const requestId=crypto.randomUUID();systemPending=requestId;
        send({cmd:'android_systemzugriff',art,requestId});systemSourcesRendered(null);
      });
      permissionButton.type='button';permissionButton.dataset.systemAccess=art;permissionButton.id='tablet-system-access-'+art;
      permissionButton.disabled=!!systemPending || !!pendingSystemImport || systemPermissions[art]==='authorized';
      row.append(permissionButton);
      if(systemPermissions[art] && systemPermissions[art]!=='authorized') {
        const state=document.createElement('span');state.id=permissionButton.id+'-state';
        state.textContent=' '+(systemPermissions[art]==='not_granted' ? systemText('permissionHelp') : tr('Unavailable'));
        permissionButton.setAttribute('aria-describedby',state.id);row.append(state);
      }
      controls.append(row);
      const sourceId='tablet-system-source-'+art;
      const choices=document.createElement('fieldset');
      choices.id=sourceId;choices.className='tablet-system-sources';choices.tabIndex=-1;
      choices.disabled=!!pendingSystemImport || systemPermissions[art]!=='authorized';
      const legend=document.createElement('legend');legend.textContent=tr(label);choices.append(legend);
      const availableSources=availableSystemSources(art);
      if (!availableSources.some(source=>source.uid===systemSelection[art])) systemSelection[art]='';
      for (const source of availableSources) {
        const option=document.createElement('label');
        const radio=document.createElement('input');
        radio.type='radio';radio.name=sourceId;radio.id=sourceId+'-'+source.uid.slice(-64);radio.value=source.uid;
        radio.checked=systemSelection[art]===source.uid;
        option.append(radio,document.createTextNode(source.name || source.uid));choices.append(option);
      }
      if (!availableSources.length) choices.append(document.createTextNode('—'));
      controls.append(choices);
      if (art==='events') {
        const range=document.createElement('div');
        range.className='tablet-system-date-range';
        for (const [key,title] of [['from','startDate'],['to','endDate']]) {
          const label=document.createElement('label');label.textContent=systemText(title)+' ';
          const input=document.createElement('input');input.type='date';input.id='tablet-system-'+key;input.value=systemDates[key];
          input.disabled=!!pendingSystemImport;input.addEventListener('change',()=>{systemDates[key]=input.value;});
          label.append(input);range.append(label);
        }
        const note=document.createElement('p');note.textContent=systemText('windowNote');range.append(note);controls.append(range);
      }
      const importButton=button(tr('Import')+' '+tr(label),()=>readSystem(art));
      importButton.id='tablet-system-import-'+art;
      const available=()=>!pendingSystemImport && !systemPending && systemPermissions[art]==='authorized' &&
        !!systemSelection[art] && !!systemSnapshot.systemImportImplemented?.[art] && !systemSnapshot.fehler;
      importButton.disabled=!available();
      choices.addEventListener('change',event=>{
        if (event.target.checked) {
          systemSelection[art]=event.target.value;importButton.disabled=!available();
        }
      });
      controls.append(importButton);
      if (art === 'contacts') {
        const all = button(`${tr('Import')} ${tr('Contacts')} (${tr('All')})`, () => readSystem(art, true));
        all.id = 'tablet-system-import-all-contacts';
        all.disabled = !availableSources.length || !!pendingSystemImport || !!systemPending ||
          systemPermissions[art] !== 'authorized' || !systemSnapshot.systemImportImplemented?.contacts || !!systemSnapshot.fehler;
        controls.append(all);
      }
    }
    const refresh=document.createElement('button');refresh.type='button';refresh.id='tablet-system-refresh';
    refresh.textContent=tr('Refresh');refresh.disabled=!!systemPending || !!pendingSystemImport;
    refresh.addEventListener('click',()=>{
      if(systemPending || !loaded || blocked || replacement) return;
      const requestId=crypto.randomUUID();systemPending=requestId;send({cmd:'eds_status',requestId});systemSourcesRendered(null);
    });controls.append(refresh);
    if (pendingSystemImport) {
      const cancel=document.createElement('button');cancel.type='button';cancel.id='tablet-system-import-cancel';cancel.textContent=tr('Cancel');
      cancel.disabled=pendingSystemImport.phase==='saving';
      const candidate=pendingSystemImport;
      cancel.addEventListener('click',()=>{
        if (pendingSystemImport!==candidate || candidate.phase==='saving') return;
        pendingSystemImport=null;
        const request=candidate.request;
        if (candidate.phase==='reading' && request && request.session===session) {
          try {native({cmd:'android_systemimport_cancel',requestId:request.requestId,readRevision:request.revision});}
          catch (_) { /* Keep late replies fenced even if the bridge has closed. */ }
        }
        systemStatus(tr('Cancel'));systemSourcesRendered(null);
      });controls.append(cancel);
    }
    if (focused) {
      let target=systemFocusReturn ? document.getElementById(systemFocusReturn) : null;
      if (target?.dataset.systemAccess && target.disabled && systemPermissions[target.dataset.systemAccess]==='authorized')
        target=document.getElementById('tablet-system-source-'+target.dataset.systemAccess);
      if (!target || !root.contains(target) || target.matches(':disabled'))
        target=root.querySelector('#tablet-system-import-cancel:not(:disabled)') || root;
      if (target!==root && target.id!=='tablet-system-import-cancel') systemFocusReturn='';
      if (target===root) target.focus({preventScroll:true});
      else target.focus();
    }
  }
  function readSystem(art, all = false) {
    const available = availableSystemSources(art).map(source => source.uid);
    const sources = all ? [...new Set(available)] : available.filter(uid => uid === systemSelection[art]).slice(0, 1);
    if (!loaded || blocked || replacement || systemPending || pendingSystemImport || pendingAction || pendingCalendar || pendingCalendarExport ||
        systemPermissions[art]!=='authorized' || !sources.length || !systemSnapshot.systemImportImplemented?.[art] || systemSnapshot.fehler) return;
    const candidate={phase:'preparing',request:null,art,all,sources,results:[],count:0,size:0};
    pendingSystemImport=candidate;systemStatus('');systemSourcesRendered(null);
    const failed=()=>{if(pendingSystemImport!==candidate)return;pendingSystemImport=null;systemStatus(tr('Import failed.'));systemSourcesRendered(null);};
    window.MagnolieTabletActions.afterSave(()=>{
      if(pendingSystemImport!==candidate || !loaded || blocked || replacement) {failed();return;}
      try {
        const range=art==='events' ? window.MagnolieTabletActions.systemRange(systemDates.from,systemDates.to) : {};
        candidate.session=session;candidate.revision=revision;candidate.range=range;
        candidate.book=window.OrganizerTest.daten();
        requestNextSystemSource(candidate);
        systemStatus(systemText('busy'));systemSourcesRendered(null);
      } catch (_) {failed();}
    },failed).then(ok=>{if(!ok)failed();}).catch(failed);
  }
  function requestNextSystemSource(candidate) {
    if (!loaded || blocked || replacement || candidate.session !== session || candidate.revision !== revision ||
        candidate.book !== window.OrganizerTest.daten() || systemPermissions[candidate.art] !== 'authorized')
      throw Error('stale_request');
    const request = {cmd:'android_systemimport',art:candidate.art,sourceUid:candidate.sources[candidate.results.length],
      requestId:crypto.randomUUID(),session,revision,...candidate.range};
    candidate.request=request;candidate.phase='reading';native(request);
  }
  function systemImport(payload) {
    const candidate=pendingSystemImport, request=candidate?.request;
    if (!candidate || !request || candidate.phase!=='reading' || payload?.requestId!==request.requestId || payload.session!==request.session) return;
    const finish=text=>{if(pendingSystemImport!==candidate)return;pendingSystemImport=null;systemStatus(text);systemSourcesRendered(null);};
    if (!loaded || blocked || replacement || payload.ok!==true || payload.complete!==true || payload.sourceUid!==request.sourceUid ||
        payload.revision!==revision || !Array.isArray(payload.records)) {finish(tr('Import failed.'));return;}
    if (candidate.all) {
      candidate.count += payload.records.length;
      candidate.size += new TextEncoder().encode(JSON.stringify(payload)).length;
      if (candidate.count > window.TabletSystemImport.MAX_RECORDS || candidate.size > window.TabletSystemImport.MAX_BYTES) {
        finish(tr('Import failed.'));return;
      }
      candidate.results.push({payload,request});
      if (candidate.results.length < candidate.sources.length) {
        try {requestNextSystemSource(candidate);} catch (_) {finish(tr('Import failed.'));}
        return;
      }
    }
    candidate.phase='preparing';systemSourcesRendered(null);
    // An editor opened during the provider query must settle before applying the result.
    window.MagnolieTabletActions.afterSave(()=>{
      if(pendingSystemImport!==candidate)return;
      if(!loaded || blocked || replacement || request.revision!==revision) {finish(tr('Import failed.'));return;}
      try {
        const T=window.OrganizerTest;
        if (candidate.book !== T.daten()) throw Error('stale_request');
        const api={empty:T.leereDaten,normalize:T.normalisiere,projectEvent:window.MagnolieTabletActions.systemEvent};
        const plan=candidate.all ? window.TabletSystemImport.prepareAllContacts(candidate.results,T.daten(),api) :
          window.TabletSystemImport.prepare(payload,request,T.daten(),api);
        candidate.phase='saving';systemSourcesRendered(null);
        if(plan.added) window.MagnolieTabletActions.importSystem(plan);
        window.MagnolieTabletActions.persist(()=>finish(tr('Imported: %(items)s.').replace('%(items)s',
          plan.added+' '+tr(request.art==='contacts'?'Contacts':'Appointments'))+' '+
          window.MagnolieI18n.ngettext('%(count)s existing entry skipped.','%(count)s existing entries skipped.',plan.skipped)
            .replace('%(count)s',String(plan.skipped))),
          ()=>finish(tr('Warning: The data could not be saved.')));
      } catch (error) {finish(['legacy_identity_conflict','identity_conflict'].includes(error?.message) ?
        systemText('identityConflict') : tr('Import failed.'));}
    },()=>finish(tr('Warning: The data could not be saved.'))).then(ok=>{if(!ok)finish(tr('Cancel'));})
      .catch(()=>finish(tr('Import failed.')));
  }
  window.TabletDav = Object.freeze({
    sourceView(payload, settings) {
      const value = payload && typeof payload==='object' ? payload : {};
      const list = (all, current) => (Array.isArray(value[all]) ? value[all] : Array.isArray(value[current]) ? value[current] : [])
        .filter(item=>item && typeof item.uid==='string' && item.uid).map(item=>({...item}));
      const calendars=list('alleKalender','kalender'), books=list('alleAdressbuecher','adressbuecher');
      const selected=Array.isArray(settings.kalenderUids) ? settings.kalenderUids : settings.kalenderUid ? [settings.kalenderUid] : [];
      const retain=(target,id)=>{
        if (typeof id==='string' && id && !target.some(item=>item.uid===id))
          target.push({uid:id,name:tr('Unavailable')+' — '+id,quelle:'unavailable',unavailable:true});
      };
      for (const id of selected) retain(calendars,id);
      retain(books,settings.adressbuchUid);
      return {...value,alleKalender:calendars,alleAdressbuecher:books,
        buchOk:value.buchOk===true || books.length>0};
    },
    sourcesRendered(payload) {
      systemSourcesRendered(payload);
      const start=document.getElementById('sync-jetzt');
      if (start) { start.disabled=true; start.title=davNotice; start.setAttribute('aria-disabled','true'); }
      const target=document.getElementById('sync-status');
      if (target) target.textContent=(typeof payload?.fehler==='string' && payload.fehler ? payload.fehler+' ' : payload?.verfuegbar===false ? tr('Unavailable')+'. ' : '')+davNotice;
    },
    accountRendered(account) {
      const form=document.getElementById('nextcloud-konto');
      if (!form) return;
      const enabled=document.getElementById('nextcloud-dav-an');
      if (enabled?.parentElement) for (const child of enabled.parentElement.childNodes)
        if (child.nodeType===3) child.textContent=' '+tr('DAV account')+' (setup and read-only discovery)';
      if (!account || typeof account.revision!=='string' || !/^[0-9a-f]{64}$/.test(account.revision)) {
        for (const control of form.querySelectorAll('input,button,select')) control.disabled=true;
        const refresh=document.createElement('button');
        refresh.type='button'; refresh.id='tablet-dav-refresh'; refresh.textContent=tr('Refresh');
        refresh.disabled=!loaded || blocked || !!replacement;
        refresh.addEventListener('click',()=>{
          if (!loaded || blocked || replacement) return;
          send({cmd:'baum_briefkasten_status'});
        });
        form.append(refresh);
      }
      renderDavFileFolder(form,account);
      renderDavOriginalsGrants(form,account);
    }
  });
  function native(message) {
    if (blocked) throw Error(tr('Warning: The data could not be saved.'));
    if (!window.TabletNative) throw Error(tr('Warning: The data could not be saved.'));
    if (message.cmd !== 'bereit') Object.assign(message,{session,revision});
    window.TabletNative.postMessage(JSON.stringify(message));
  }
  function chooseContactPhoto(onFile, onError) {
    if (!loaded || blocked || replacement || pendingContactPhoto) {
      onError(tr('The photo could not be read.'));
      return;
    }
    const requestId = crypto.randomUUID();
    pendingContactPhoto = {requestId, session, revision, onFile, onError};
    try { native({cmd:'tablet_contact_photo', requestId}); }
    catch (_) {
      pendingContactPhoto = null;
      onError(tr('The photo could not be read.'));
    }
  }
  function contactPhotoPicked(payload) {
    const request = pendingContactPhoto;
    if (!request || payload?.requestId !== request.requestId || payload.session !== request.session) return;
    pendingContactPhoto = null;
    if (!loaded || blocked || replacement || payload.cancelled === true) return;
    const isCurrent = () => loaded && !blocked && !replacement &&
      session === request.session && revision === request.revision;
    let file;
    try {
      if (payload.ok !== true || payload.revision !== request.revision || !isCurrent() ||
          !/^image\/(?:jpeg|png|webp|gif)$/.test(payload.mimeType) || typeof payload.base64 !== 'string' ||
          payload.base64.length > 4 * Math.ceil(8 * 1024 * 1024 / 3))
        throw Error('Invalid contact photo result');
      const binary = atob(payload.base64);
      const bytes = new Uint8Array(binary.length);
      for (let index = 0; index < binary.length; index++) bytes[index] = binary.charCodeAt(index);
      file = new File([bytes], '', {type:payload.mimeType});
    } catch (_) {
      request.onError(tr('The photo could not be read.'));
      return;
    }
    request.onFile(file, isCurrent);
  }
  function alarms() {
    const T = window.OrganizerTest, data = T.daten(), result = new Map();
    const settings = data.einstellungen.erinnerung;
    if (!settings.an) return [];
    const schoolHolidaySource = T.schulferienQuellenPruefer(data);
    const add = (item, time, section, custom, mode = '', title = item.titel, detachedRelative = false) => {
      if (!Number.isFinite(time) || time <= 0) return;
      const source = item.icsQuelleId || item.syncKalenderUid || item.kalenderQuelle?.id || '';
      const originalKey = [section, source, item.id, time];
      if (detachedRelative) originalKey.push(mode);
      const originalDeliveryKey = JSON.stringify(originalKey);
      // The vault qualifies equality for stored exceptions. Don't apply the
      // cross-source observance key first, which does not include their RID.
      const detached = detachedRelative || (mode === 'absolute' && Array.isArray(item.icsRoundtrip) &&
        item.icsRoundtrip.some(line => /^\s*RECURRENCE-ID[;:]/i.test(line)));
      const copy = section === 'kalender' && !custom && !detached ? T.kalenderKopieErinnerungsschluessel(item,time) : null;
      const copyKey = copy === null ? null : JSON.stringify([section, '\u0000calendar-copy', copy, time]);
      const deliveryKey = copyKey !== null && copyKey.length <= 4096 ? copyKey : originalDeliveryKey;
      // Absolute alarms are added first, retaining their privacy-aware title.
      if (!result.has(deliveryKey)) {
        const id = section+':'+item.id+':'+(mode && mode !== 'due' ? mode+':' : '')+time;
        const alarm = {id, deliveryKey, at:time, title:String(title || tr('Untitled')).slice(0,300), section, custom};
        if (deliveryKey !== originalDeliveryKey) alarm.deliveryAliases = new Set();
        result.set(deliveryKey,alarm);
      }
      const aliases = result.get(deliveryKey).deliveryAliases;
      if (!aliases) return;
      aliases.add(originalDeliveryKey);
      const previousCopy = T.kalenderKopieErinnerungsschluessel(item,time,false);
      if (previousCopy !== null && previousCopy !== copy) {
        const previousKey = JSON.stringify([section, '\u0000calendar-copy', previousCopy, time]);
        if (previousKey.length <= 4096) aliases.add(previousKey);
      }
    };
    // Refs #161: schedule the verified period separately; its source remains
    // excluded from ordinary/individual/ICS alarms. The key has no trigger date.
    const today = Date.now(), periodWindow = 370 * 86400000;
    for (const period of T.schulferienPerioden(data, today - 3 * 86400000, today + periodWindow)) {
      if (period.vertraulich && data.einstellungen.sicherheit?.vertraulicheErinnerungen !== true) continue;
      const at = +T.terminZeitpunkt({ datum: period.von, zeit: "" }) -
        Math.max(0, Math.min(120, Number(settings.vorlauf) || 0)) * 60000;
      if (!Number.isFinite(at) || at <= 0) continue;
      result.set(period.key, { id: period.key, deliveryKey: period.key, at,
        title: String(period.name || tr('Untitled')).slice(0, 300), section: 'kalender', custom: false });
    }
    const recurring = x => !Array.isArray(x.icsRoundtrip || []) ||
      (x.icsRoundtrip || []).some(line => /^\s*(RRULE|RDATE|EXDATE|EXRULE|RECURRENCE-ID)\b/i.test(line)) ||
      ['icsZusatzDaten','icsZusatzTermine','icsAusnahmen','icsAusnahmeTermine','icsOverrides','icsRangeOverrides']
        .some(key => (x[key] || []).length) || x.rrule ||
      (x.wiederholung?.art && !['none','keine'].includes(x.wiederholung.art));
    const absolute = window.MagnolieTabletActions.absoluteAlarms;
    for (const item of data.termine.concat(T.customTermineFuerErinnerung())) {
      // The book's explicit source choice also covers imported absolute alarms.
      // Filter the projection only; retain every original calendar record.
      if (schoolHolidaySource(item)) continue;
      const custom = item.id.startsWith('custom:');
      for (const {at,titel} of absolute(item,false)) add(item,at,'kalender',custom,'absolute',titel);
      if (!custom && Array.isArray(item.icsRoundtrip) && item.icsRoundtrip.some(line => /^RECURRENCE-ID[;:]/i.test(line))) {
        for (const {at,mode} of window.MagnolieTabletActions.detachedRelativeAlarms(item,Number(settings.vorlauf) || 0)) {
          add(item,at,'kalender',false,mode,item.titel,true);
        }
        continue;
      }
      if (recurring(item)) continue;
      const time = +T.terminZeitpunkt(item);
      const offsets = new Set();
      if (!item.individuelleErinnerungTage || item.standardErinnerung !== false) offsets.add(settings.vorlauf);
      if (item.individuelleErinnerungTage) offsets.add(item.individuelleErinnerungTage*1440);
      for (const offset of offsets) add(item,time-offset*60000,'kalender',item.id.startsWith('custom:'));
      for (const alarm of item.alarme || []) if (alarm.bearbeitbar && alarm.aktiviert) {
        const base = alarm.related === 'END' ? +T.terminZeitpunkt({datum:item.endDatum || item.datum,
          zeit:item.endZeit || item.zeit}) : time;
        add(item,base-alarm.offsetMinuten*60000,'kalender',item.id.startsWith('custom:'));
      }
    }
    for (const item of data.aufgaben.concat(T.customAufgabenFuerErinnerung())) {
      for (const {at,titel} of absolute(item,true)) add(item,at,'aufgaben',item.id.startsWith('custom:'),'absolute',titel);
      const days = Number(item.individuelleErinnerungTage || 0);
      if (item.erledigt || !item.faellig || !item.erinnern && !days) continue;
      if (recurring(item)) { status(beta(0)); continue; }
      try {
        if (![0,1,2,3,4,5,6,7].includes(days)) throw Error('Invalid lead days');
        const lines = item.icsRoundtrip || [];
        if (!Array.isArray(lines) || lines.some(line => typeof line !== 'string' || !/^[A-Z][A-Z0-9-]*(?:;[^:\r\n]+)?:[^\r\n]*$/i.test(line))) throw Error('Invalid ICS');
        if (String(item.icsStatus || '').toUpperCase() === 'CANCELLED' ||
            lines.some(line => /^STATUS:(CANCELLED|COMPLETED)$/i.test(line))) continue;
        const starts=lines.filter(line => /^DTSTART[;:]/i.test(line));
        if (starts.length > 1) throw Error('Ambiguous DTSTART');
        if (starts.length) {
          const parsed = T.icsExpansion(item,-Infinity,Infinity,true);
          if (!parsed || parsed.length !== 1) throw Error('Invalid one-off ICS');
        }
        const dues = lines.filter(line => /^DUE[;:]/i.test(line));
        if (dues.length > 1) throw Error('Ambiguous DUE');
        // Reuse the canonical timezone resolver, but never pass it a recurrence rule.
        // Calendar-day subtraction happens in source wall time, not UTC elapsed hours.
        const at = lead => {
          let parameters = '', stamp;
          if (dues.length) {
            const raw = /^DUE((?:;(?:TZID="?[^";:\r\n]+"?|VALUE=DATE(?:-TIME)?))*):(\d{8}(?:T\d{4}(?:\d{2})?Z?)?)$/i.exec(dues[0]);
            if (!raw || /TZID=/i.test(raw[1]) && raw[2].endsWith('Z')) throw Error('Unsupported DUE');
            const keys=[...raw[1].matchAll(/;(TZID|VALUE)=/gi)].map(m=>m[1].toUpperCase());
            if (new Set(keys).size !== keys.length || /;VALUE=DATE(?:;|$)/i.test(raw[1]) && raw[2].length !== 8 ||
                raw[2].length === 8 && /TZID=|VALUE=DATE-TIME/i.test(raw[1])) throw Error('Conflicting DUE parameters');
            parameters = raw[1].replace(/;VALUE=DATE(?:-TIME)?/i,''); stamp = raw[2];
            if (stamp.length === 8) { parameters=''; stamp += 'T080000'; }
          } else {
            if (!/^\d{4}-\d{2}-\d{2}$/.test(item.faellig) || item.faelligZeit && !/^\d{2}:\d{2}(?::\d{2})?$/.test(item.faelligZeit)) throw Error('Invalid due date/time');
            stamp = item.faellig.replaceAll('-','')+'T'+(item.faelligZeit || '08:00').replaceAll(':','').padEnd(6,'0');
          }
          const iso = stamp.slice(0,4)+'-'+stamp.slice(4,6)+'-'+stamp.slice(6,8);
          const day = new Date(iso+'T00:00:00Z');
          if (!Number.isFinite(+day) || day.toISOString().slice(0,10) !== iso) throw Error('Invalid source date');
          day.setUTCDate(day.getUTCDate()-lead);
          const shifted = day.toISOString().slice(0,10).replaceAll('-','')+stamp.slice(8);
          const resolved = T.icsExpansion({icsRoundtrip:['DTSTART'+parameters+':'+shifted,'DURATION:PT0S'],
            icsTimezones:item.icsTimezones || []},-Infinity,Infinity);
          if (!resolved || resolved.length !== 1) throw Error('Unresolved source time');
          return resolved[0].icsStartUtc;
        };
        const due = at(0), early = days ? at(days) : null;
        const custom = item.id.startsWith('custom:');
        if (item.erinnern) add(item,due,'aufgaben',custom,'due');
        if (days) add(item,early,'aufgaben',custom,'early-'+days);
      } catch (_) { status(beta(0)); }
    }
    return Array.from(result.values(), alarm => {
      if (alarm.deliveryAliases) alarm.deliveryAliases = [...alarm.deliveryAliases];
      return alarm;
    }).sort((a,b)=>a.at-b.at);
  }
  function send(message) {
    if (message.cmd === 'sozial' && message.dienst==='custom' && message.aktionArt==='url' &&
        typeof message.wert==='string' && message.wert===message.aktionZiel &&
        Object.keys(message).every(key=>['cmd','dienst','wert','aktionArt','aktionZiel','land'].includes(key))) {
      if (!loaded || blocked || replacement || pendingSystemImport || pendingAttachment) throw Error(beta(0));
      const requestId=crypto.randomUUID();pendingAttachment={requestId};
      const failed=()=>{if(pendingAttachment?.requestId!==requestId)return;pendingAttachment=null;status(tr('Unavailable'));};
      // Native checks the saved attachment and the URI again before Android receives the explicit handoff.
      window.MagnolieTabletActions.afterSave(()=>{
        if(pendingAttachment?.requestId!==requestId || !loaded || blocked || replacement) {failed();return;}
        pendingAttachment.session=session;pendingAttachment.revision=revision;
        native({...message,requestId});
      },failed).then(ok=>{if(!ok)failed();}).catch(failed);
      return;
    }
    if (message.cmd === 'export') {
      if (!['ics-termine','ics-aufgaben','ics-jahrestage'].includes(message.art) || !Array.isArray(message.daten) ||
          Object.keys(message).some(key=>!['cmd','art','daten'].includes(key))) throw Error(beta(0));
      exportCalendar(message.art); return;
    }
    if (message.cmd === 'import') {
      if (message.art !== 'ics' || Object.keys(message).some(key=>!['cmd','art','schulferienToken'].includes(key)) ||
          message.schulferienToken !== undefined && (typeof message.schulferienToken !== 'string' ||
            !message.schulferienToken || message.schulferienToken.length>1024 || /[\x00-\x1f\x7f]/.test(message.schulferienToken))) throw Error(beta(0));
      action('tablet_import','ics',message.schulferienToken || ''); return;
    }
    if (davCommands.has(message.cmd) && (!loaded || blocked || replacement)) throw Error(tr('Warning: The data could not be saved.'));
    if (message.cmd === 'contributor_pruefen' && (!loaded || blocked || replacement)) throw Error(beta(0));
    if (message.cmd === 'mutations_snapshot' &&
        (!loaded || blocked || replacement || !contactCheckpointReasons.has(message.reason))) throw Error(beta(0));
    if (message.cmd === 'handbuch_oeffnen') {
      if (!loaded || blocked || replacement) throw Error(beta(0));
      native({cmd:message.cmd, language:window.MagnolieI18n.locale()});
      return;
    }
    if (!supported.has(message.cmd)) {
      rejected.add(message.cmd);
      status(beta(0)+' '+message.cmd);
      // Throw rather than let the desktop's Bruecke.sende report a false success.
      throw Error(beta(0));
    }
    // The shared startup timer can fire while native activation is still pending.
    // Native reads the persisted reminder state, not the timer's supplied snapshot.
    if (message.cmd === 'erinnerung_einrichten' && session && !loaded && !blocked && !replacement) {
      startupReminderPending = true;
      return;
    }
    if (message.cmd === 'speichern') {
      if (!loaded || replacement) throw Error(tr('Warning: The data could not be saved.'));
      message.alarms = alarms();
    }
    native(message);
  }
  window.webkit = {messageHandlers:{bridge:{postMessage: text => send(JSON.parse(text))}}};
  function releaseSchoolImport(candidate) {
    if (candidate?.schoolHolidayToken) window.App.importErgebnis({art:'ics',abgebrochen:true,
      schulferienToken:candidate.schoolHolidayToken});
  }
  function action(cmd, format = 'json', schoolHolidayToken = '') {
    if (typeof schoolHolidayToken !== 'string' || schoolHolidayToken.length>1024 || /[\x00-\x1f\x7f]/.test(schoolHolidayToken) ||
        schoolHolidayToken && (cmd !== 'tablet_import' || format !== 'ics')) throw Error(beta(0));
    if (!loaded || blocked || replacement || pendingAction || pendingCalendar || pendingCalendarExport || pendingSystemImport) {
      releaseSchoolImport({schoolHolidayToken}); return;
    }
    if (cmd === 'tablet_import' && !['json','ics'].includes(format)) throw Error(beta(0));
    if (cmd === 'tablet_export_ics' && !['ics-termine','ics-aufgaben','ics-jahrestage'].includes(format)) throw Error(beta(0));
    // Reuse the desktop editor guard and its durable-save queue before opening SAF.
    pendingAction = cmd;
    let calendar;
    window.MagnolieTabletActions.afterSave(() => {
      pendingAction = null;
      if (cmd === 'tablet_import') {
        const requestId = Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
        if (format === 'ics') pendingCalendar = calendar = {requestId,schoolHolidayToken};
        native({cmd,format,requestId});
      } else if (cmd === 'tablet_export_ics') {
        const requestId = Array.from(crypto.getRandomValues(new Uint8Array(16)),byte=>byte.toString(16).padStart(2,'0')).join('');
        pendingCalendarExport={requestId}; native({cmd,art:format,requestId});
      } else native({cmd});
    }).then(ok => { if (!ok) { pendingAction = null; releaseSchoolImport({schoolHolidayToken}); } })
      .catch(() => {
        pendingAction = null;
        if (calendar && pendingCalendar === calendar) pendingCalendar = null;
        releaseSchoolImport({schoolHolidayToken}); status(tr('Import failed.'));
      });
  }
  function exportCalendar(kind) { action('tablet_export_ics',kind); }
  function calendarMetadata(data, payload, commit) {
    const metadata = payload.icsImportMetadata;
    if (!metadata) return false;
    const hash = metadata.sourceSHA256, old = data.icsImportSources;
    if (metadata.version !== 1 || typeof hash !== 'string' || !/^[a-f0-9]{64}$/.test(hash) ||
        !Array.isArray(metadata.calendarProperties) || metadata.calendarProperties.some(line=>typeof line!=='string') ||
        (old !== undefined && (!old || typeof old!=='object' || Array.isArray(old)))) throw Error(tr('Import failed.'));
    if (old && Object.hasOwn(old,hash)) {
      if (JSON.stringify(old[hash]) !== JSON.stringify(metadata)) throw Error(tr('Import failed.'));
      return false;
    }
    if (commit) {
      if (old === undefined) data.icsImportSources = {};
      data.icsImportSources[hash] = JSON.parse(JSON.stringify(metadata));
    }
    return true;
  }
  async function calendarImport(payload) {
    const candidate = pendingCalendar;
    if (!loaded || blocked || replacement || !candidate || candidate.requestId !== payload.requestId ||
        payload.session !== session || (!payload.fehler && payload.revision !== revision) || candidate.received) return;
    candidate.received = true;
    const finish = () => {
      if (pendingCalendar !== candidate) return;
      pendingCalendar = null;
      releaseSchoolImport(candidate);
      if (Number.isSafeInteger(payload.pickerToken)) native({cmd:'tablet_calendar_import_done',
        requestId:payload.requestId,pickerToken:payload.pickerToken});
    };
    if (payload.fehler) { pendingCalendar=null; releaseSchoolImport(candidate); status(tr('Import failed.')); return; }
    try {
      const source = payload.data, data = window.OrganizerTest.daten();
      if (!source || !source.icsImportMetadata || !['termine','aufgaben','jahrestage'].every(key=>Array.isArray(source[key]))) throw Error(tr('Import failed.'));
      const incoming = {...source};
      delete incoming.schulferienToken;
      if (candidate.schoolHolidayToken) { incoming.art='ics'; incoming.schulferienToken=candidate.schoolHolidayToken; }
      const bytes = text => new TextEncoder().encode(text).length;
      const size = bytes(JSON.stringify(incoming));
      if (size > 8*1024*1024 || ['termine','aufgaben','jahrestage'].reduce((sum,key)=>sum+incoming[key].length,0)>5000 || size + bytes(JSON.stringify(data)) > 16*1024*1024) throw Error(tr('Import failed.'));
      calendarMetadata(data,incoming,false);
      await Promise.resolve(window.App.importErgebnis(incoming));
      if (pendingCalendar !== candidate || blocked || replacement) return;
      const saved = await new Promise(resolve=>window.MagnolieTabletActions.persist(()=>resolve(true),()=>resolve(false)));
      if (!saved) status(tr('Warning: The data could not be saved.'));
      finish();
    } catch (_) { status(tr('Import failed.')); finish(); }
  }
  function saveRegional(control) {
    if (!loaded || blocked || replacement || pendingAction || pendingCalendar || control.disabled || window.MagnolieTabletActions.guardBusy()) return;
    const fields = {language:'sprache',formatLocale:'formatgebiet',hourCycle:'stunden',
      firstDayOfWeek:'wochenanfang',temperatureUnit:'temperatur',timeZone:'zeitzone',homeCountry:'heimatland'};
    const values = Object.fromEntries(Object.entries(fields).map(([key,id])=>
      [key,document.getElementById('regional-'+id).value.trim()]));
    const T=window.OrganizerTest, book=T.daten(), before=book.einstellungen.regional;
    const expected=JSON.stringify(before);
    // Reuse canonical validation and retain imported regional extension fields.
    const regional={...before,...T.normalisiere({...T.daten(),einstellungen:{...T.daten().einstellungen,
      regional:{...before,...values}}}).einstellungen.regional};
    const owner=Symbol('tablet_regional');
    pendingAction=owner; control.disabled=true;
    let done=false;
    const finish=success=>{
      if (done) return;
      done=true;
      control.disabled=false;
      if (pendingAction!==owner) return;
      pendingAction=null;
      if (!loaded || blocked || replacement) return;
      status(tr(success ? 'Regional settings saved. Restart the Organizer to apply them completely.' :
        'The regional settings could not be saved.'));
    };
    // First settle an active editor and its save. Then acknowledge the changed
    // preferences only after the existing native whole-document save succeeds.
    window.MagnolieTabletActions.afterSave(()=>{
      if (done || pendingAction!==owner || !loaded || blocked || replacement) { finish(false); return; }
      try {
        const confirmed=window.MagnolieTabletActions.applyRegional(book,expected,regional);
        window.MagnolieTabletActions.persist(()=>{
          try { finish(confirmed()); } catch (_) { finish(false); }
        },()=>finish(false));
      } catch (_) { finish(false); }
    },()=>finish(false)).then(ok=>{if(!ok) finish(false);}).catch(()=>finish(false));
  }
  function initialize(payload) {
    if (session || blocked) return;
    if (typeof payload.session !== 'string' || typeof payload.revision !== 'string') throw Error('Missing native session');
    session=payload.session; revision=payload.revision;
    calendarRepairDeclined = payload.calendarRepairDeclined === true;
    const T = window.OrganizerTest;
    let data = payload.daten;
    if (data === null) {
      data = T.leereDaten();
      data.einstellungen.regional.language = navigator.language;
      data.einstellungen.allgemein.hilfsrahmen = true;
      data.einstellungen.allgemein.handbuchHinweisGezeigt = true;
      data.einstellungen.update.automatisch = false;
      data.einstellungen.schrift.rechtschreibung = false;
    }
    // Desktop integration preferences are retained on disk, never advertised as Android services.
    try { if (payload.daten !== null) validateImport(JSON.stringify(data)); }
    catch (_) { blockStorage({text:tr('Import failed.'),outcome:'load-validation'}); return; }
    window.App.init({daten:data,neu:false,regional:data.einstellungen.regional,
      trayVerfuegbar:false,handbuchInstalliert:true,datenPfad:'Android / AES-GCM / Keystore',
      contributorAktiv:payload.contributorAktiv === true});
    T.oeffneBuch();
    native({cmd:'tablet_loaded'});
    applyCapabilities();
  }
  function validateImport(text) {
    const input = JSON.parse(text), T = window.OrganizerTest;
    if (!input || input.version !== T.leereDaten().version) throw Error(tr('Import failed.'));
    for (const k of ['termine','aufgaben','kontakte','notizen']) if (!Array.isArray(input[k])) throw Error(tr('Import failed.'));
    const normalized = T.normalisiere(JSON.parse(text));
    // Reject lossy imports instead of quietly discarding invalid rows or nested attachments.
    function counts(before, after, path = '$') {
      if (Array.isArray(before)) {
        // Canonical contact normalization folds legacy telefon/mobil aliases into
        // the typed number, adding e.g. VOICE to CELL on a later load. This is
        // lossless metadata enrichment, not a dropped contact/attachment/row.
        if (/^\$\.kontakte\[\d+\]\.telefone\[\d+\]\.typen$/.test(path) &&
            Array.isArray(after) && before.every(x=>typeof x==='string' && after.includes(x)) &&
            after.every(x=>typeof x==='string') && after.length>=before.length) return;
        if (!Array.isArray(after) || before.length !== after.length) throw Error(tr('Import failed.')+' '+path);
        before.forEach((x,i)=>counts(x,after[i],path+'['+i+']'));
      } else if (before && typeof before === 'object') {
        for (const [k,v] of Object.entries(before)) {
          if (!after || !Object.hasOwn(after,k)) throw Error(tr('Import failed.')+' '+path+'.'+k);
          counts(v,after[k],path+'.'+k);
        }
      }
    }
    counts(input,normalized);
    return normalized;
  }
  function blockStorage(payload) {
    drawingFocus?.close();
    systemPermissions={}; systemPending=null;systemSnapshot={};pendingSystemImport=null;pendingAttachment=null;pendingContactPhoto=null;
    blocked=true; loaded=false; startupReminderPending=false; pendingAction=null; pendingCalendar=null; pendingCalendarExport=null;
    document.getElementById('schreibtisch').inert=true;
    document.querySelectorAll('[role=dialog]').forEach(el=>{el.inert=true;});
    status((payload.text || tr('Warning: The data could not be saved.'))+' ['+payload.outcome+']');
    if (!document.getElementById('tablet-reload')) {
      const reload=button(tr('Open organizer'),()=>location.reload()); reload.id='tablet-reload';
      document.getElementById('tablet-feedback').append(reload);
    }
  }
  window.Tablet = {
    alarms, validateImport, action, rejected, calendarMetadata, exportCalendar,systemText, chooseContactPhoto,
    aboutLimits() { return beta(1); },
    orderBookTabs(sections, render) {
      renderBookTabs = render;
      const byId = new Map(sections.map(section => [section.id, section]));
      bookTabOrder = [...new Set([...bookTabOrder.filter(id => byId.has(id)), ...byId.keys()])];
      return bookTabOrder.map(id => byId.get(id));
    },
    openBookDetail(render) {
      if (!document.body.classList.contains('tablet-compact')) {
        render();
        return;
      }
      const pages = document.getElementById('seiten');
      const overview = document.getElementById('inhalt-links');
      const scrollTop = overview.scrollTop;
      render();
      overview.scrollTop = scrollTop;
      const detail = document.getElementById('seite-rechts');
      pages.scrollBy({left: detail.getBoundingClientRect().left - pages.getBoundingClientRect().left,
        behavior:'instant'});
      const heading = detail.querySelector('#kopf-rechts h2');
      if (heading) {
        heading.tabIndex = -1;
        heading.focus({preventScroll:true});
      }
    },
    renderContactAddressChoice(section, sender, choices) {
      if (!choices.length) return;
      const row = document.createElement('label');
      row.className = 'tablet-contact-address';
      row.textContent = tr('Contacts') + ': ';
      const select = document.createElement('select');
      select.id = 'tablet-choose-contact-address';
      const placeholder = document.createElement('option');
      placeholder.value=''; placeholder.textContent=tr('Choose an address'); select.append(placeholder);
      for (const [index, choice] of choices.entries()) {
        const option = document.createElement('option');
        option.value=String(index); option.textContent=choice.bezeichnung; select.append(option);
      }
      select.addEventListener('change', () => {
        if (select.value === '') return;
        const {name, adresse} = choices[Number(select.value)];
        sender.value = [name, adresse.strasse, adresse.zusatz, [adresse.plz, adresse.ort].filter(Boolean).join(' '),
          adresse.region, adresse.land].filter(Boolean).join('\n');
        sender.dispatchEvent(new Event('input',{bubbles:true}));
        select.value='';
      });
      row.append(select);
      section.append(row);
    },
    bindDrawingFocus({owner, toolbar, surface, status: drawingStatus, editor, title, register, unregister, back}) {
      const expand = button('⤢', () => {
        if (drawingFocus || !owner.isConnected || blocked || replacement) return;
        const veil = document.createElement('div'), panel = document.createElement('div');
        veil.className='eingabe-schleier tablet-drawing-focus-shell';
        panel.className='tablet-drawing-focus-view'; panel.setAttribute('aria-label',title);
        const heading = document.createElement('header'), name = document.createElement('h2');
        name.textContent=title;
        const done = button(tr('Close'), close);
        const nodes = [toolbar, surface, drawingStatus];
        const observer = new MutationObserver(() => {if (!owner.isConnected) close();});
        function close() {
          if (drawingFocus?.close !== close) return;
          drawingFocus=null; observer.disconnect(); editor.finish();
          if (owner.isConnected) owner.append(...nodes);
          unregister(veil); veil.remove();
        }
        heading.append(name,done);panel.append(heading);veil.append(panel);
        editor.finish();document.body.append(veil);panel.append(...nodes);
        drawingFocus={close,back};
        observer.observe(document.body,{childList:true,subtree:true});
        register(veil,panel,{vorher:expand,anfang:done,schliessen:close});
      });
      expand.classList.add('tablet-drawing-expand');
      expand.title = tr('Zoom in');
      expand.setAttribute('aria-label',`${tr('Drawing sheet')}: ${tr('Zoom in')}`);
      expand.setAttribute('aria-haspopup','dialog');
      toolbar.insertBefore(expand,toolbar.querySelector('.zeichen-aktionen'));
    },
    dismissDrawingFocus() {drawingFocus?.close();},
    backFromDrawingFocus() {
      if (!drawingFocus) return false;
      drawingFocus.back();
      return true;
    },
    setKeyboardVisible(visible) {
      document.body.classList.toggle('tablet-keyboard', visible);
      layoutKeyboardField();
    },
    setBookOrientation(portrait) {
      nativeBookPortrait = portrait;
      refreshBookLayout?.();
    },
    openContactWebsite(url) { send({cmd:'tablet_contact_website',url}); },
    get declinedRepairReady() { return calendarRepairDeclined && loaded && !blocked; },
    flush() { if (loaded && !replacement) window.OrganizerTest.speichereJetzt(); },
    receive(message) {
      if (typeof message === 'string') message = JSON.parse(message);
      const p = message.payload;
      if (davCallbacks.has(message.callback)) {
        if (loaded && !blocked && !replacement) window.App[message.callback](p);
        return;
      }
      switch (message.callback) {
        case 'davOriginaleOrdnerPruefung': finishDavFileFolder(p); break;
        case 'davOriginaleFreigabe': finishDavOriginalsGrant(p); break;
        case 'calendarRepairPreview': {
          if (session || blocked) break;
          let valid = false;
          try {
            const checked = validateImport(JSON.stringify(p.daten));
            valid = checked.termine.some(row => row.id === p.retainedId);
          } catch (_) {}
          window.TabletNative?.postMessage(JSON.stringify({
            cmd:'tablet_calendar_repair_preview', session:p.session, revision:p.revision, valid,
          }));
          break;
        }
        case 'init': initialize(p); break;
        case 'ready': {
          if (blocked || p.session !== session || p.revision !== revision) break;
          automaticBookLayout = p.bookLayoutAutomatic !== false;
          manualCompactBook = p.bookLayoutCompact === true;
          refreshBookLayout?.();
          if (Array.isArray(p.bookTabOrder) && p.bookTabOrder.length > 0) {
            bookTabOrder = p.bookTabOrder;
            renderBookTabs?.();
          }
          const refreshReminders = startupReminderPending;
          startupReminderPending=false;
          loaded=true;
          // Opening the declined original must not itself request a rewrite.
          if (!calendarRepairDeclined) window.Tablet.flush();
          if (refreshReminders && !blocked && !replacement) native({cmd:'erinnerung_einrichten'});
          break;
        }
        case 'gespeichert':
          if (!loaded || blocked || p.session !== session || p.expectedRevision !== revision) break;
          if (p.reloadRequired) { blockStorage({text:p.fehler,outcome:p.outcome}); break; }
          if (!window.MagnolieTabletActions.currentSave(p.id)) break;
          if (p.ok===true) {
            if (typeof p.revision!=='string' || p.revision===revision ||
                !/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(p.revision)) break;
            revision=p.revision;
          } else if (typeof pendingAction!=='symbol') pendingAction=null;
          window.App.gespeichert(p); break;
        case 'mutationsSnapshot': {
          if (!loaded || blocked || p.session !== session) break;
          const ok = p.ok === true && p.revision === revision && !replacement;
          window.App.mutationsSnapshot({token:p.token, ok});
          break;
        }
        case 'contributorGeprueft':
          if (loaded && !blocked && !replacement && p.session === session) window.App.contributorGeprueft(p);
          break;
        case 'exportErgebnis':
          if (!loaded || blocked || replacement || !pendingCalendarExport || pendingCalendarExport.requestId!==p.requestId || p.session!==session) break;
          pendingCalendarExport=null;
          status(p.ok===true ? tr('Saved.') : p.abgebrochen ? tr('Cancel') : tr('Export failed.')); break;
        case 'calendarImport': void calendarImport(p); break;
        case 'androidSystemImport': systemImport(p); break;
        case 'contactPhotoPicked': contactPhotoPicked(p); break;
        case 'externalAttachmentResult':
          if(!loaded || blocked || replacement || p.requestId!==pendingAttachment?.requestId ||
              p.session!==pendingAttachment.session || p.revision!==pendingAttachment.revision) break;
          pendingAttachment=null;status(p.ok===true ? '' : tr('Unavailable'));break;
        case 'importCandidate':
          if (!loaded || blocked || replacement) break;
          try {
            validateImport(p.text);
            replacement = {token:p.token};
            // Native retains the selected bytes. Neither a replacement body nor authorization comes from imported JSON.
            native({cmd:'tablet_replace',token:p.token});
          } catch (_) { replacement = null; native({cmd:'tablet_import_cancel',token:p.token}); status(tr('Import failed.')); }
          break;
        case 'replaced':
          if (blocked || p.token !== replacement?.token) break;
          blockStorage({text:tr('Saved.'),outcome:'committed'}); location.reload(); break;
        case 'restoreFailed':
          if (p.token === replacement?.token) blockStorage(p); break;
        case 'storageBlocked': blockStorage(p); break;
        case 'cancelled':
          if (pendingCalendarExport) {
            if (p.requestId!==pendingCalendarExport.requestId) break;
            pendingCalendarExport=null;
          }
          if (blocked || replacement && p.token !== replacement.token) break;
          if (pendingCalendar && pendingCalendar.requestId !== p.requestId) break;
          releaseSchoolImport(pendingCalendar);
          pendingCalendar=null;
          replacement=null; pendingAction=null; status(tr('Cancel')); break;
        case 'feiertageErgebnis': if (loaded && !blocked && !replacement) window.App.feiertageErgebnis(p); break;
        case 'clipboard': window.App.ablage({text:p}); break;
        case 'notificationConsent':
          if (!loaded || replacement || blocked || p.session !== session || p.revision !== revision) break;
          window.OrganizerTest.daten().einstellungen.erinnerung.an = p.enabled === true;
          window.Tablet.flush(); break;
        case 'notice': if (!blocked) status(tr(p)); break;
        case 'error': if (!blocked) { pendingAction=null; status(tr(p)); } break;
        default: throw Error('Unknown native callback');
      }
    }
  };
  if (window.TabletNative) window.TabletNative.onmessage = event => window.Tablet.receive(event.data);
  function button(label, fn) {
    const b = document.createElement('button'); b.className = 'knopf'; b.textContent = label;
    b.type = 'button'; b.addEventListener('click',fn); return b;
  }
  function chooseBookLayout(automatic, compact) {
    if (!loaded || blocked || replacement) return;
    automaticBookLayout = automatic;
    manualCompactBook = compact;
    native({cmd:'tablet_book_layout', automatic, compact});
    refreshBookLayout();
  }
  function bindBookLayout(tabs, pages) {
    const control = button('', () => chooseBookLayout(false, !manualCompactBook));
    control.id = 'tablet-book-layout';
    control.className = 'leisten-knopf';
    control.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      '<path d="M3 5h18v14H3z M12 7v10"/><path/></svg>';
    const indicator = control.querySelector('path:last-child');
    const label = () => {
      control.title = beta(4);
      control.setAttribute('aria-label', control.title);
      pages.setAttribute('aria-label', tr('Pages'));
    };
    document.querySelector('#statusleiste .status-rechts').append(control);
    new MutationObserver(label).observe(document.documentElement, {attributes:true, attributeFilter:['lang']});
    label();
    function update() {
      const portrait = nativeBookPortrait ?? (window.innerHeight > window.innerWidth);
      const compact = automaticBookLayout ? portrait : manualCompactBook;
      document.body.classList.toggle('tablet-compact', compact);
      pages.tabIndex = compact ? 0 : -1;
      control.hidden = automaticBookLayout;
      control.setAttribute('aria-pressed', String(compact));
      indicator.setAttribute('d', compact ? 'M5 8h5 M14 8h5' : 'M1 9h2 M1 13h2 M21 9h2 M21 13h2');
      const setting = document.getElementById('tablet-auto-book-layout');
      if (setting) setting.checked = automaticBookLayout;
      const choice = document.getElementById('tablet-manual-book-layout');
      if (choice) {
        choice.parentElement.hidden = automaticBookLayout;
        choice.value = compact ? 'compact' : 'normal';
      }
      if (compact) revealActiveTab(tabs, '[aria-current="page"]');
    }
    update();
    return update;
  }
  function bindBookTabDrag(tabs) {
    let press;
    let suppressClick = false;
    const underPointer = event => {
      const hit = document.elementFromPoint(event.clientX,event.clientY)?.closest('.registerknopf');
      return hit && tabs.contains(hit) ? hit : null;
    };
    const clean = () => {
      clearTimeout(press?.timer);
      press?.source.removeAttribute('data-tablet-tab-dragging');
      press?.target?.removeAttribute('data-tablet-tab-drop');
      press = null;
    };
    tabs.addEventListener('pointerdown', event => {
      suppressClick = false;
      if (!loaded || blocked || replacement || press || !event.isPrimary || event.button !== 0 ||
          !document.body.classList.contains('tablet-compact')) return;
      const source = event.target.closest('.registerknopf');
      if (!source) return;
      const current = {source, id:event.pointerId, x:event.clientX, y:event.clientY};
      current.timer = setTimeout(() => {
        if (press !== current || !tabs.contains(source) || blocked || replacement ||
            !document.body.classList.contains('tablet-compact')) return;
        press.dragging = true;
        source.setAttribute('data-tablet-tab-dragging','');
        tabs.setPointerCapture(current.id);
      }, 450);
      press = current;
    });
    tabs.addEventListener('pointermove', event => {
      if (event.pointerId !== press?.id) return;
      if (!press.dragging) {
        if (Math.hypot(event.clientX - press.x,event.clientY - press.y) > 10) clean();
        return;
      }
      const target = underPointer(event);
      if (target === press.target) return;
      press.target?.removeAttribute('data-tablet-tab-drop');
      press.target = target;
      if (target && target !== press.source) target.setAttribute('data-tablet-tab-drop','');
    });
    tabs.addEventListener('pointerleave', () => { if (press && !press.dragging) clean(); });
    tabs.addEventListener('pointercancel', event => { if (event.pointerId === press?.id) clean(); });
    tabs.addEventListener('lostpointercapture', event => {
      if (event.target === tabs && event.pointerId === press?.id) clean();
    });
    tabs.addEventListener('pointerup', event => {
      if (event.pointerId !== press?.id) return;
      const {source, dragging} = press;
      const target = dragging ? underPointer(event) : null;
      clean();
      suppressClick = dragging === true;
      if (!target || target === source || !tabs.contains(source) || blocked || replacement ||
          !document.body.classList.contains('tablet-compact')) return;
      const visible = [...tabs.querySelectorAll('.registerknopf')].map(tab => tab.dataset.fokus.slice(9));
      const from = visible.indexOf(source.dataset.fokus.slice(9)), to = visible.indexOf(target.dataset.fokus.slice(9));
      visible.splice(to,0,visible.splice(from,1)[0]);
      const included = new Set(visible);
      let index = 0;
      bookTabOrder = bookTabOrder.map(id => included.has(id) ? visible[index++] : id);
      native({cmd:'tablet_book_tab_order', order:bookTabOrder});
      renderBookTabs();
    });
    tabs.addEventListener('click', event => {
      if (!suppressClick || event.detail === 0) return;
      suppressClick = false;
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);
    tabs.addEventListener('contextmenu', event => {
      if (document.body.classList.contains('tablet-compact') && event.target.closest('.registerknopf')) event.preventDefault();
    });
  }
  let settingsTabs;
  function applyCapabilities() {
    const strip = document.querySelector('.einst-reiter');
    // The shared settings renderer replaces the strip when a tab is selected.
    // Changes inside the current panel must not undo the user's swipe.
    if (strip !== settingsTabs) {
      settingsTabs = strip;
      if (strip) requestAnimationFrame(() => revealActiveTab(strip, '[aria-selected="true"]'));
    }
    const general = document.getElementById('einst-seite-allgemein');
    if (general && !general.querySelector('#tablet-auto-book-layout')) {
      const option = document.createElement('label');
      option.className = 'hak hakzeile';
      const field = document.createElement('input');
      field.id = 'tablet-auto-book-layout';
      field.type = 'checkbox';
      field.checked = automaticBookLayout;
      field.addEventListener('change', () => {
        const automatic = field.checked;
        field.checked = automaticBookLayout;
        chooseBookLayout(automatic, document.body.classList.contains('tablet-compact'));
      });
      option.append(field, document.createTextNode(' ' + beta(5)));
      const manual = document.createElement('label');
      manual.className = 'tablet-manual-layout';
      manual.hidden = automaticBookLayout;
      const choice = document.createElement('select');
      choice.id = 'tablet-manual-book-layout';
      choice.className = 'feld';
      choice.append(new Option(tr('Normal'), 'normal'), new Option(beta(4), 'compact'));
      choice.value = manualCompactBook ? 'compact' : 'normal';
      choice.addEventListener('change', () => {
        const compact = choice.value === 'compact';
        choice.value = manualCompactBook ? 'compact' : 'normal';
        if (!automaticBookLayout) chooseBookLayout(false, compact);
      });
      manual.append(document.createTextNode(beta(6)), choice);
      general.prepend(option, manual);
    }
    const syncStart=document.getElementById('sync-jetzt'); if (syncStart) syncStart.disabled=true;
    for (const id of ['baum','sicherheit']) {
      const b = document.getElementById('einst-tab-'+id);
      if (id==='baum' && b) b.hidden=true;
      if (b && !b.disabled) { b.disabled = true; b.title = beta(0); b.setAttribute('aria-disabled','true'); }
      const page = document.getElementById('einst-seite-'+id);
      if (page && !page.dataset.tablet) {
        page.dataset.tablet='true'; page.textContent=beta(0)+' '+beta(1);
      }
    }
    for (const id of ['import','export','erinnerung']) {
      const page = document.getElementById('einst-seite-'+id);
      if (!page || page.dataset.tablet) continue;
      page.dataset.tablet = 'true'; page.replaceChildren();
      const p = document.createElement('p'); p.textContent = beta(1); page.append(p);
      page.append(button(tr(id==='import'?'Import':id==='export'?'Export':'Notifications')+
        (id==='erinnerung'?'':' JSON'),()=>action('tablet_'+(id==='erinnerung'?'notifications':id))));
      if (id==='export') {
        for (const [kind,label] of [['ics-termine','Appointments (.ics)'],['ics-aufgaben','Tasks (.ics)'],['ics-jahrestage','Anniversaries (.ics)']])
          page.append(button(tr(label),()=>window.MagnolieTabletActions.exportCalendar(kind)));
        const note=document.createElement('p'); note.textContent=beta(3); page.append(note);
      }
      if (id==='import') {
        page.append(button(tr('Import')+' ICS',()=>action('tablet_import','ics')));
        const note=document.createElement('p'); note.textContent=beta(2); page.append(note);
      }
    }
    const unsupportedIds = ['erinnerung-wecken','knopf-sicherung',
       'ort-zeitzonenmanagement',
       'adressen-route','adressen-soziale-symbole'];
    for (const id of unsupportedIds) {
      const b = document.getElementById(id);
      if (b && !b.disabled) { b.disabled = true; b.title = beta(0); }
    }
    // Contact communication buttons have no IDs and may contain icon labels.
    // Local phone/email fields remain editable; these actions have no native backend.
    const route = document.getElementById('adressen-route');
    if (route) route.closest('label').hidden = true;
    const routeHint = document.getElementById('adressen-route-hinweis');
    if (routeHint) routeHint.hidden = true;
    for (const b of document.querySelectorAll('.kontakt-sms,.kontakt-anruf,.k-wege button:not(.tablet-map-action,.tablet-email-action)')) {
      b.disabled=true; b.title=beta(0); b.setAttribute('aria-disabled','true');
    }
    const tray = document.getElementById('allgemein-gruppe-tray');
    if (tray) tray.hidden = true;
    document.querySelectorAll('#allgemein-gruppe-sicherung :is(input, button, select)').forEach(b => {
      b.disabled = true; b.title = beta(0);
    });
    const davControlIds=new Set(['dav-konto-art','nextcloud-dav-an','briefkasten-url','briefkasten-benutzer','briefkasten-kennwort']);
    for (const b of document.querySelectorAll('button[id],input[id],select[id]')) {
      if (b.closest('#nextcloud-konto') && davControlIds.has(b.id)) continue;
      if (/(?:sicherung|cloud|journal|telefon|sms|handbuch|wetter|eds|medikament-such)/.test(b.id)) {
        b.disabled=true; b.title=beta(0);
      }
    }
    // These actions require native desktop services, unlike local binder editing.
    const labels = ['Synchronize','Send SMS','Call','Write a letter','Show on map','Route',
      'Check for updates','ODS','Export ODS'];
    for (const b of document.querySelectorAll('button')) if (labels.some(x=>b.textContent.trim()===tr(x)) && !b.disabled) {
      b.disabled = true; b.title = beta(0);
    }
    for (const b of document.querySelectorAll('input[type=file],.eingabe-datei-knopf,.notiz-anhang-symbol,.notiz-anhang-bild,.notiz-anhang-name')) {
      b.disabled=true; b.title=beta(0);
    }
    for (const b of document.querySelectorAll('.notiz-zusatz-knopf')) {
      if ([tr('Image'),'PDF',tr('Choose photo…')].includes(b.textContent.trim())) {
        b.disabled=true; b.title=beta(0);
      }
    }
  }
  document.addEventListener('DOMContentLoaded',()=>{
    const tabs = document.createElement('nav');
    tabs.id = 'tablet-register-strip'; tabs.setAttribute('aria-label', tr('Tabs'));
    const book = document.getElementById('buch');
    const leftTabs = document.getElementById('register-links');
    leftTabs.before(tabs);
    tabs.append(leftTabs, document.getElementById('register-rechts'));
    const pages = document.getElementById('seiten');
    pages.setAttribute('role', 'region');
    refreshBookLayout = bindBookLayout(tabs, pages);
    bindBookTabDrag(tabs);
    pages.addEventListener('keydown', event => {
      if ((event.target !== pages && !event.target.matches('#kopf-rechts h2')) ||
          !document.body.classList.contains('tablet-compact') ||
          !['ArrowLeft','ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      pages.focus({preventScroll:true});
      const rtl = document.documentElement.dir === 'rtl';
      const next = (event.key === 'ArrowRight') !== rtl;
      pages.scrollTo({left: next ? (rtl ? -pages.clientWidth : pages.clientWidth) : 0, behavior:'instant'});
    });
    let activeTab;
    const keepActiveTabVisible = () => {
      const buttons = [...tabs.querySelectorAll('.registerknopf')];
      book.style.setProperty('--tablet-tab-count', buttons.length);
      const firstRow = buttons.length === 5 ? 2 : buttons.length === 7 ? 3 : 0;
      buttons.forEach((tab, index) => tab.toggleAttribute('data-tablet-first-row', index < firstRow));
      const current = tabs.querySelector('[aria-current="page"]');
      if (current === activeTab) return;
      if (current?.dataset.fokus !== activeTab?.dataset.fokus && document.body.classList.contains('tablet-compact')) {
        pages.scrollLeft = 0;
      }
      activeTab=current;
      revealActiveTab(tabs, '[aria-current="page"]');
    };
    new MutationObserver(keepActiveTabVisible).observe(tabs,{childList:true,subtree:true,attributes:true,attributeFilter:['aria-current']});
    window.addEventListener('resize',()=>{
      refreshBookLayout();
      revealActiveTab(settingsTabs, '[aria-selected="true"]');
      if (document.body.classList.contains('tablet-keyboard')) layoutKeyboardField();
    });
    for (const event of ['focusin','focusout']) document.addEventListener(event,()=>{
      if (document.body.classList.contains('tablet-keyboard')) layoutKeyboardField();
    });
    const feedback = document.createElement('aside'); feedback.id = 'tablet-feedback'; feedback.hidden = true;
    const notice = document.createElement('p'); notice.id='tablet-status'; notice.setAttribute('role','status');
    feedback.append(notice);
    document.body.append(feedback);
    new MutationObserver(applyCapabilities).observe(document.body,{childList:true,subtree:true});
    document.addEventListener('click',event=>{
      const control=event.target.closest('#regional-speichern');
      if (!control) return;
      event.preventDefault(); event.stopImmediatePropagation();
      saveRegional(control);
    },true);
    document.addEventListener('contextmenu',event=>{
      if (event.target.closest('.kontakt-sms,.kontakt-anruf')?.disabled) {
        event.preventDefault(); event.stopImmediatePropagation(); status(beta(0));
      }
    },true);
    document.addEventListener('visibilitychange',()=>{if(document.hidden) window.Tablet.flush();});
    if (!window.TabletNative) {
      document.getElementById('schreibtisch').inert = true;
      status(tr('Warning: The data could not be saved.'), true);
    }
  });
})();
