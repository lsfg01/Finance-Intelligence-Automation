(() => {
 const el = id => document.getElementById(id);
 const endpoint = '/api/news/selections';
 const storageKey = 'news-selections-v1';
 const labels = {
  'market-insights':'Market Insights', 'news-content':'News & Content', perspective:'Perspective',
  noticias:'Noticias', analisis:'Análisis', lectura:'Lectura manual', insight:'Mercado', edgar:'Presentaciones',
  editorial:'Editorial', investment:'Anuncios de inversión', news:'Noticia', analysis:'Análisis',
  direct:'Directa', composition:'Por composición', theme:'Tema solicitado',
  subject:'Sujeto', participant:'Participante', topic:'Tema',
  ok:'Consultada', empty:'Sin novedades', partial:'Parcial', failed:'Falló', disabled:'Desactivada', link:'Solo enlace',
  sources_disabled:'Todas las fuentes están desactivadas.',
  manual_links_only:'Las fuentes activas son enlaces de lectura manual.',
  no_new_documents:'Las fuentes consultadas no devolvieron novedades para el periodo.',
  no_resolved_sources:'Las fuentes activas carecen de una identidad que permita consultarlas.',
  no_relevant_documents:'Ninguna publicación cumple las reglas de selección.',
  identidad_ambigua:'Identidad ambigua', mencion_incidental:'Mención incidental',
  sin_permiso:'Campo sin permiso de cita', sin_relacion_documental:'Sin relación documental',
  fuera_de_corte:'Fuera del corte', filtro_de_idioma_o_tipo:'Excluida por idioma o tipo',
  'versión_anterior':'Versión anterior',
 };
 const label = value => labels[value] || value;
 const utcFormat = new Intl.DateTimeFormat('es-ES',{
  dateStyle:'short', timeStyle:'short', timeZone:'UTC',
 });
 const date = value => utcFormat.format(new Date(value)) + ' UTC';
 const requestKey = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), value=>value.toString(16).padStart(2,'0')).join('');
 const json = (method, body, headers={}) => ({
  method, headers:{'Content-Type':'application/json', ...headers}, body:JSON.stringify(body),
 });
 const selectionUrl = id => endpoint + '/' + encodeURIComponent(id);
 const scopeKey = scope => JSON.stringify(scope);
 const link = (url, title) => {
  try {
   const target = new URL(url);
   if (['https:', 'http:'].includes(target.protocol)) {
    return `<a href="${esc(target.href)}" target="_blank" rel="noopener noreferrer">${esc(title)}</a>`;
   }
  } catch {}
  return '';
 };

 let catalog = [];
 let config;
 let configPending = false;
 let scope;
 let holdings = new Map();
 let history = [];
 let current;
 let revision = 0;
 let busy = false;
 let portfolioPending = true;
 let requestedValuation = false;
 let retry;
 let requestedId = new URL(location.href).searchParams.get('noticias');
 try { history = JSON.parse(sessionStorage.getItem(storageKey) || '[]'); } catch {}

 function status(message, tone='') {
  el('news-status').textContent = message;
  el('news-status').dataset.tone = tone;
 }

 function controls() {
  el('news-refresh').disabled = busy || portfolioPending || configPending || !scope || !config;
  el('news-window').disabled = busy;
 }

 function publisher(sourceId, section) {
  return catalog.find(item=>item.source_id === sourceId && item.section === section)?.publisher || sourceId;
 }

 function showConfig() {
  const entries = [
   ...catalog.map(item=>{
    const saved = config.channels.find(channel=>channel.source_id === item.source_id && channel.section === item.section);
    return {item, channel:saved || {...item, enabled:false, priority:0}};
   }),
   ...config.channels.filter(channel=>channel.manual_url).map(channel=>({item:channel, channel})),
  ];
  el('news-config-fields').innerHTML = entries.map(({item, channel})=>{
   const name = channel.manual_url || `${item.publisher} · ${label(item.section)}`;
   const types = (item.content_types || []).map(type=>`<label><span><input type="checkbox" name="type" value="${esc(type)}"
     ${!channel.content_types.length || channel.content_types.includes(type) ? 'checked' : ''}> ${esc(label(type))}</span></label>`).join('');
   return `<div class="source-fields" data-source="${esc(channel.source_id)}" data-section="${esc(channel.section)}"
     data-manual="${esc(channel.manual_url || '')}">
     <h3>${esc(name)}</h3>
     ${item.mode === 'live' ? '<p class="small muted">Fuente oficial · La consulta en vivo se habilita en el worker.</p>' : ''}
     <div class="holdings-controls">
       <label><span><input type="checkbox" name="enabled" aria-label="${esc('Activar ' + name)}" ${channel.enabled ? 'checked' : ''}> Activa</span></label>
       ${channel.manual_url ? '' : `<label>Prioridad (0 primero) <input type="number" min="0" step="1" required name="priority"
           aria-label="${esc('Prioridad de ' + name)}" value="${channel.priority}"></label>`}
       ${types}
     </div>
     ${link(channel.manual_url || item.reference_url, channel.manual_url ? 'Abrir enlace de lectura' : 'Abrir sección de referencia')}
    </div>`;
  }).join('') + `<div class="holdings-controls">
   <label><span><input name="theme-data-centers" type="checkbox" ${config.themes.includes('centros-de-datos') ? 'checked' : ''}> Centros de datos</span></label>
   ${[['es','Español'],['en','Inglés']].map(([id,name])=>`<label><span><input name="language" type="checkbox" value="${id}" ${config.languages.includes(id) ? 'checked' : ''}> ${name}</span></label>`).join('')}
   <label>Máximo de noticias <input type="number" name="top-k" required min="1" step="1" value="${config.top_k}"></label>
  </div>`;
 }

 async function loadConfig() {
  configPending = true;
  controls();
  el('news-save-sources').disabled = true;
  try {
   const [available, saved] = await Promise.all([api('/api/sources'), api('/api/sources/config')]);
   catalog = available.sections;
   config = saved;
   showConfig();
   el('news-config-status').textContent = '';
   el('news-reload-sources').hidden = true;
   el('news-save-sources').disabled = false;
  } catch (error) {
   el('news-config-status').textContent = error.message;
   el('news-reload-sources').hidden = false;
  } finally {
   configPending = false;
   controls();
  }
 }

 el('news-reload-sources').addEventListener('click', loadConfig);
 el('news-config-form').addEventListener('submit', async event=>{
  event.preventDefault();
  if (!config || configPending) return;
  const form = event.currentTarget;
  const message = el('news-config-status');
  const channels = [];
  for (const row of form.querySelectorAll('[data-source]')) {
   const enabled = row.querySelector('[name="enabled"]').checked;
   const types = [...row.querySelectorAll('[name="type"]:checked')].map(input=>input.value);
   if (enabled && !types.length && !row.dataset.manual) {
    message.textContent = 'Elige al menos un tipo de publicación para cada sección activa.';
    row.querySelector('[name="type"]').focus();
    return;
   }
   channels.push({
    source_id:row.dataset.source, section:row.dataset.section, enabled,
    priority:row.querySelector('[name="priority"]')?.valueAsNumber || 0, content_types:types,
    manual_url:row.dataset.manual || null,
   });
  }
  const manual = el('news-manual-link').value.trim();
  if (manual) {
   channels.push({source_id:'manual-' + requestKey(), section:'lectura', manual_url:manual, enabled:true});
  }
  const fields = new FormData(form);
  const themes = config.themes.filter(theme=>theme !== 'centros-de-datos');
  if (fields.has('theme-data-centers')) themes.push('centros-de-datos');
  configPending = true;
  controls();
  message.textContent = 'Guardando preferencias…';
  el('news-save-sources').disabled = true;
  try {
   config = await api('/api/sources/config', json('PUT',{
    ...config, channels, themes, languages:fields.getAll('language'), top_k:Number(fields.get('top-k')),
   }));
   retry = undefined;
   el('news-manual-link').value = '';
   showConfig();
   message.textContent = 'Preferencias guardadas. Actualiza noticias para aplicarlas a una nueva bandeja.';
   el('news-reload-sources').hidden = true;
  } catch (error) {
   message.textContent = error.message;
   el('news-reload-sources').hidden = false;
  } finally {
   configPending = false;
   el('news-save-sources').disabled = false;
   controls();
  }
 });

 function showHistory() {
  const matches = history.filter(item=>item.scope === scopeKey(scope));
  el('news-history-label').hidden = !matches.length;
  el('news-history').replaceChildren(
   new Option('Elige una bandeja',''),
   ...matches.map(item=>new Option(`${date(item.sealed)} · ${item.id.slice(0,8)}`, item.id)),
  );
  el('news-history').value = matches.some(item=>item.id === current) ? current : '';
 }

 function remember(bundle) {
  current = bundle.selection_id;
  history = [{id:current, scope:scopeKey(scope), sealed:bundle.sealed_at}, ...history.filter(item=>item.id !== current)];
  sessionStorage.setItem(storageKey, JSON.stringify(history));
  showHistory();
  setSelectionLink(current);
 }

 function setSelectionLink(id) {
  const url = new URL(location.href);
  if (id) url.searchParams.set('noticias',id);
  else url.searchParams.delete('noticias');
  window.history.replaceState(null,'',url);
 }

 function dateWindow() {
  const mode = el('news-window').value;
  if (mode === 'demo') return {mode:'manual', start:'2026-11-20T10:00:00Z', end:'2026-11-27T10:00:00Z'};
  if (mode === 'automatic') return {mode:'since_last_success'};
  const start = el('news-start').value;
  const end = el('news-end').value;
  if (!start || !end || start >= end) throw new Error('Introduce dos fechas UTC con el inicio anterior al fin.');
  return {mode:'manual', start:new Date(start+'Z').toISOString(), end:new Date(end+'Z').toISOString()};
 }

 function newsTitle(doc) {
  return doc.fields.find(field=>field.name === 'title')?.value || `Publicación ${doc.local_ref || doc.document_id}`;
 }

 function newsCard(card, documents, components) {
  const document = documents.get(card.representative);
  const summary = document.fields.find(field=>field.name === 'summary');
  const metadata = Object.fromEntries(document.fields.filter(field=>field.kind === 'source_metadata')
   .map(field=>[field.name,field.value]));
  const others = card.document_versions.filter(id=>id !== card.representative);
  const matches = card.relations.map(item=>{
   const record = documents.get(item.document_version_id);
   const name = item.theme === 'centros-de-datos' ? 'Centros de datos' :
    item.theme || holdings.get(item.position_id) || item.instrument_id;
   const component = components.find(component=>component.composition_id === item.composition_id &&
    component.instrument_id === item.instrument_id && component.issuer_id === item.issuer_id);
   const composition = component ? ` · ${esc(component.source)} · ${esc(component.as_of)} · ${component.weight == null ?
    'Peso desconocido' : esc(fmt(Number(component.weight)*100)) + ' %'}` : '';
   const quoteSection = item.evidence.kind === 'original_text' &&
    record.fields.find(field=>field.name === 'evidence_section')?.value;
   const quoteUrl = quoteSection && record.fields.find(field=>field.name === 'evidence_url')?.value;
   return `<li><strong>${esc(name)}</strong> · ${esc(label(item.relation))} · ${esc(label(item.role))}${composition}
    <blockquote>${esc(item.evidence.excerpt)}</blockquote>
    <span class="small muted">${esc(newsTitle(record))} · ${esc(date(record.published_at))} · ${esc(quoteSection || item.evidence.field)}</span>
    ${quoteUrl ? link(quoteUrl,'Abrir pasaje en SEC EDGAR') : ''}</li>`;
  }).join('');
  const source = catalog.find(item=>item.source_id === document.source_id && item.section === document.section);
  return `<li value="${card.rank}">
   <h3>${esc(newsTitle(document))}</h3>
   <p class="small muted">${esc(publisher(document.source_id,document.section))} · ${esc(label(document.section))}
    · ${metadata.filingDate ? 'Presentada ' + esc(metadata.filingDate) : esc(date(document.published_at))}
    ${document.event_on ? ' · Fecha del hecho ' + esc(document.event_on) : ''}
    ${metadata.headline_kind === 'original' ? ' · Titular del emisor' : ''}
    ${metadata.headline_kind === 'constructed' ? ' · Titular elaborado a partir del expediente' : ''}
    · ${document.origin === 'sample' ? 'Simulada' : 'Fuente externa'}</p>
   <p>${esc(card.reason)}</p>
   <details class="news-detail"><summary>Ver evidencia de ${esc(newsTitle(document))}</summary>
    ${summary?.citable ? `<blockquote>${esc(summary.value)}</blockquote>` : ''}
    <p class="small muted">Editor: ${esc(document.publisher)}
     ${document.originator ? ' · Autor u origen: ' + esc(document.originator) : ''}</p>
    <p class="small muted">Recuperada ${esc(date(document.captured_at))}</p>
    ${metadata.accessionNumber ? `<p class="small muted">CIK ${esc(metadata.cik)} · Formulario ${esc(metadata.form)}
     · Acceso <code>${esc(metadata.accessionNumber)}</code>
     ${metadata.acceptanceDateTime ? ' · Aceptada ' + esc(date(metadata.acceptanceDateTime)) : ''}</p>` : ''}
    <p class="small muted">Versión documental <code>${esc(document.version_id)}</code></p>
    ${metadata.evidence_sha256 ? `<p class="small muted">Huella SHA-256 del pasaje fuente <code>${esc(metadata.evidence_sha256)}</code></p>` : ''}
    <ul>${matches}</ul>
    ${others.length ? `<p>Otras publicaciones del grupo</p><ul>${others.map(id=>{
     const other = documents.get(id);
     return `<li>${esc(newsTitle(other))} · ${esc(publisher(other.source_id,other.section))} · ${esc(date(other.published_at))}
      ${link(other.canonical_url, 'Abrir original autorizado')}</li>`;
    }).join('')}</ul>` : ''}
    <p>${link(document.canonical_url,'Abrir original autorizado')}
     ${metadata.event_date_url ? link(metadata.event_date_url,'Abrir fuente de la fecha del hecho') : ''}
     ${source ? link(source.reference_url,'Abrir sección de referencia') : ''}</p>
   </details>
  </li>`;
 }

 function coverageList(coverage, preferences) {
  return `<ul>${coverage.map(row=>{
   const manualUrl = preferences?.channels.find(channel=>channel.source_id === row.source_id &&
    channel.section === row.section)?.manual_url;
   const name = manualUrl ? 'Enlace de lectura' : publisher(row.source_id,row.section);
   return `<li><strong>${esc(name)} · ${esc(label(row.section))}</strong>
   ${row.partition ? ` · CIK ${esc(row.partition)}` : ''}
   · ${esc(row.status === 'empty' && !row.interval && row.gaps?.length ? 'Sin cobertura' : label(row.status))} · ${row.received} recibidas, ${row.admitted} admitidas
   ${row.interval ? `<br><span class="small muted">${esc(date(row.interval.start))} a ${esc(date(row.interval.end))}</span>` : ''}
   ${row.status === 'link' ? `<br>${link(manualUrl,'Abrir enlace de lectura')}` : ''}
   ${row.error ? `<br>${esc(row.error)}` : ''}
   ${row.late ? `<br>${row.late} llegada(s) tardía(s)` : ''}
   ${row.gaps?.length ? `<br>${row.gaps.map(esc).join(' · ')}` : ''}</li>`;
  }).join('')}</ul>`;
 }

 function showSelection(result) {
  if (result.status === 'failed') {
   status(result.error || 'No se pudo preparar la bandeja.', 'problem');
   if (!current && result.coverage.length) el('news-selection').innerHTML = coverageList(result.coverage);
   return;
  }
  const bundle = result.evidence;
  remember(bundle);
  if (result.outcome === 'partial') status('Cobertura parcial. Consulta el estado de cada fuente.', 'problem');
  else if (result.outcome === 'empty') status(label(result.empty_reason));
  else status('Bandeja guardada.');
  const documents = new Map(bundle.documents.map(item=>[item.version_id,item]));
  el('news-selection').innerHTML = `
   <p class="small muted">Bandeja <code data-selection-id>${esc(bundle.selection_id)}</code>
    · Cartera v${bundle.portfolio.portfolio_version} · Preferencias v${bundle.configuration.version}</p>
   <p class="small muted">Valoración <code>${esc(bundle.portfolio.valuation_id)}</code></p>
   <p class="small muted">Publicaciones desde ${esc(date(bundle.window.start))} hasta ${esc(date(bundle.window.end))}
    · Sellada ${esc(date(bundle.sealed_at))}</p>
   <details class="news-detail"><summary>Cobertura de fuentes</summary>${coverageList(bundle.coverage,bundle.configuration)}</details>
   ${bundle.cards.length ? `<ol class="news-list">${bundle.cards.map(card=>newsCard(card,documents,bundle.portfolio.components)).join('')}</ol>` : ''}
   <details id="news-audit" class="news-detail"><summary>Por qué quedó fuera</summary><div></div></details>`;
  const audit = el('news-audit');
  audit.addEventListener('toggle', async ()=>{
   if (!audit.open || audit.dataset.loaded) return;
   const content = audit.querySelector('div');
   audit.dataset.loaded = 'pending';
   content.textContent = 'Cargando auditoría…';
   try {
    const record = await api(selectionUrl(bundle.selection_id)+'/audit');
    const first = record.first_excluded;
    const originals = new Map(record.first_excluded_documents.map(item=>[item.version_id,item]));
    content.innerHTML = first ? `<ol class="news-list" start="${first.rank}">${newsCard(first,originals,bundle.portfolio.components)}</ol>` : '';
    const discarded = record.entries.filter(item=>item.status === 'excluded');
    content.innerHTML += discarded.length ? `<ul>${discarded.map(item=>
     `<li><code>${esc(item.document_version_id)}</code> · ${esc(label(item.reason))}</li>`).join('')}</ul>` :
     '<p>No hay candidatos descartados en esta bandeja.</p>';
    if (record.positions_without_identity?.length) {
     const names = record.positions_without_identity.map(id=>esc(holdings.get(id) || id));
     content.innerHTML += `<p>Posiciones sin referencias utilizables para noticias · ${names.join(', ')}</p>`;
    }
   } catch (error) {
    content.textContent = error.message;
    delete audit.dataset.loaded;
   }
  });
 }

 async function follow(id, token) {
  for (let attempt=0; attempt<120 && token === revision; attempt++) {
   const result = await api(selectionUrl(id));
   if (token !== revision) return;
   if (scopeKey(result.portfolio_selection) !== scopeKey(scope)) {
    throw new Error('La bandeja pertenece a otra cartera o valoración.');
   }
   if (result.status === 'sealed' || result.status === 'failed') {
    showSelection(result);
    if (result.status === 'sealed' || result.new_selection_required) retry = undefined;
    return;
   }
   status(result.status === 'queued' ? 'Noticias en cola…' : 'Preparando noticias…');
   await new Promise(resolve=>setTimeout(resolve,500));
  }
  if (token === revision) status('La actualización sigue pendiente. Pulsa Actualizar noticias para consultar el mismo intento.');
 }

 async function operation(action) {
  const token = ++revision;
  busy = true;
  controls();
  try { await action(token); }
  catch (error) { if (token === revision) status(error.message,'problem'); }
  finally {
   if (token === revision) {
    busy = false;
    controls();
   }
  }
 }

 el('news-window').addEventListener('change',()=>{
  el('news-manual').hidden = el('news-window').value !== 'manual';
 });
 el('news-refresh').addEventListener('click',()=>operation(async token=>{
  const request = {portfolio_selection:scope, evidence_request:{source_config_version:config.version, window:dateWindow()}};
  const body = JSON.stringify(request);
  if (retry?.body !== body) retry = {body, key:requestKey()};
  status('Solicitando noticias…');
  const {id} = await api(endpoint, json('POST',request,{'Idempotency-Key':retry.key}));
  await follow(id,token);
 }));
 el('news-history').addEventListener('change',()=>{
  const id = el('news-history').value;
  if (id) operation(token=>follow(id,token));
 });
 el('news-choose-portfolio').addEventListener('click',()=>el('portfolio-select').focus());
 el('news-value-portfolio').addEventListener('click',()=>{
  const simulated = el('simulate-prices');
  if (simulated.hidden) el('refresh-prices').focus();
  else {
   requestedValuation = true;
   simulated.click();
  }
 });

 window.addEventListener('portfolio:valuation',event=>{
  const {data, busy:loading, canSimulate, name, error} = event.detail || {};
  if (typeof loading !== 'boolean') return;
  el('news-status').dataset.initialized = 'true';
  portfolioPending = loading;
  const choose = el('news-choose-portfolio');
  choose.textContent = data ? 'Cambiar cartera' : 'Elegir cartera';
  choose.disabled = loading || !el('portfolio-select').options.length;
  el('news-import').hidden = Boolean(data?.valuation);
  el('news-import').disabled = loading;
  const value = el('news-value-portfolio');
  value.hidden = !data || Boolean(data.valuation);
  value.disabled = loading;
  value.textContent = canSimulate ? 'Crear valoración simulada' : 'Ir a Actualizar precios';
  const retryPortfolio = el('news-retry-portfolio');
  retryPortfolio.textContent = 'Reintentar carga';
  retryPortfolio.hidden = !error || loading;
  const mode = {imported:'Valoración del CSV', simulated:'Valoración simulada', live:'Valoración de mercado'};
  el('news-portfolio').textContent = data ? `${name} · ${mode[data.valuation_mode] || 'Sin valoración guardada'}` : '';
  const next = data?.valuation ? {
   portfolio_id:data.portfolio.portfolio_id, portfolio_version:data.portfolio.version,
   valuation_id:data.valuation.snapshot_id,
  } : undefined;
  if (!next) {
   if (loading) status('Cargando cartera…');
   else if (error) status('No se pudo cargar la cartera. ' + error,'problem');
   else if (!data) status('Elige una cartera o importa un CSV. La importación guarda su valoración.');
   else if (canSimulate) status('Crea una valoración simulada para actualizar noticias de esta cartera.');
   else status('Actualiza los precios de esta cartera o importa un CSV con valoración.');
  }
  controls();
  if (requestedValuation && !loading) {
   requestedValuation = false;
   if (next && !el('news-refresh').disabled) el('news-refresh').focus();
  }
  if (scopeKey(scope) === scopeKey(next)) return;
  ++revision;
  busy = false;
  retry = current = undefined;
  scope = next;
  holdings = new Map((data?.portfolio.positions || []).map(item=>{
   const quote = data?.imported?.export.rows.find(row=>row.instrument_id === item.instrument_id &&
    row.listing_id === item.listing_id);
   const reference = item.references?.[0];
   return [item.position_id, quote?.label || reference?.original_symbol || reference?.name || item.instrument_id];
  }));
  el('news-selection').replaceChildren();
  showHistory();
  controls();
  if (scope) {
   const id = requestedId || history.find(item=>item.scope === scopeKey(scope))?.id;
   requestedId = undefined;
   if (id) operation(token=>follow(id,token));
   else {
    setSelectionLink();
    status('Actualiza noticias para la valoración visible.');
   }
  }
 });

 loadConfig();
})();
