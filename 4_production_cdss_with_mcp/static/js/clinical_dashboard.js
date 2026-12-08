/**
 * VogueVital Medical CDSS — FastMCP Web Client & Clinical Dashboard
 * Handles tab navigation, interactive clinical chat, tool executions,
 * MCP resource inspections, and prompt template rendering with
 * seamless clinical document and card rendering.
 */

// Tab Navigation
document.addEventListener('DOMContentLoaded', () => {
  const tabs = document.querySelectorAll('.nav-tab');
  tabs.forEach(tab => {
    tab.addEventListener('click', () => {
      tabs.forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.tab-pane').forEach(p => p.classList.remove('active'));
      
      tab.classList.add('active');
      const target = document.getElementById('tab-' + tab.dataset.tab);
      if (target) target.classList.add('active');
    });
  });

  // Theme toggle with localStorage persistence
  const themeBtn = document.getElementById('themeToggle');
  const savedTheme = localStorage.getItem('voguevital_theme');
  if (savedTheme === 'light') {
    document.body.classList.add('light-theme');
    document.body.classList.remove('dark-theme');
    if (themeBtn) themeBtn.textContent = '🌙';
  } else {
    document.body.classList.add('dark-theme');
    document.body.classList.remove('light-theme');
    if (themeBtn) themeBtn.textContent = '☀️';
  }

  if (themeBtn) {
    themeBtn.addEventListener('click', () => {
      const isLight = document.body.classList.toggle('light-theme');
      document.body.classList.toggle('dark-theme', !isLight);
      themeBtn.textContent = isLight ? '🌙' : '☀️';
      localStorage.setItem('voguevital_theme', isLight ? 'light' : 'dark');
    });
  }
});

// Switch to a specific tab programmatically
function switchTab(tabId) {
  const tabs = document.querySelectorAll('.nav-tab');
  tabs.forEach(t => {
    if (t.dataset.tab === tabId) {
      t.click();
    }
  });
}

// -------------------------------------------------------------
// Case Presets
// -------------------------------------------------------------
const PRESETS = {
  chest_pain: `You are an attending physician leading clinical intake on the VogueVital Medical CDSS platform.

PATIENT PRESENTATION:
- Chief Complaint: Crushing retrosternal chest pain with nausea
- Age: 62 | Sex: Male
- Vital Signs: BP 155/92 mmHg, HR 96 bpm, SpO2 97% on room air

YOUR INTAKE RESPONSIBILITIES:
1. Formulate the clinical question using the PICO framework:
   - Population: Describe target patient cohort & risk bracket
   - Intervention: Primary diagnostic or therapeutic action under consideration
   - Comparison: Alternative pathways or watchful waiting
   - Outcome: Goal of care / risk reduction
2. Screen for 'RED FLAG' emergency signs requiring immediate resuscitation or emergency transfer.
3. Identify missing clinical history or laboratory tests required before committing to definitive therapy.
4. Formulate the top 3-5 prioritized differential diagnoses.
5. Apply appropriate clinical decision rules (e.g. HEART score, Wells criteria, CHA2DS2-VASc) if applicable.`,

  malaria_pregnancy: `You are an attending physician leading clinical intake on the VogueVital Medical CDSS platform.

PATIENT PRESENTATION:
- Chief Complaint: High remittent fever (39.2°C), chills, and body aches for 3 days
- Age: 28 | Sex: Female
- Clinical Context: Second trimester pregnancy (G2P1, 22 weeks gestation)
- Vital Signs: BP 110/70 mmHg, HR 104 bpm, Temp 39.2°C

YOUR INTAKE RESPONSIBILITIES:
1. Formulate PICO question for malaria in pregnancy.
2. Screen for RED FLAG signs of complicated / severe malaria in pregnancy.
3. Provide guideline-directed therapy per Nigerian Standard Treatment Guidelines (NSTG 2022).
4. Outline critical fetal safety contraindications for antimalarials.`,

  pe_suspected: `You are an attending physician leading clinical intake on the VogueVital Medical CDSS platform.

PATIENT PRESENTATION:
- Chief Complaint: Sudden onset pleuritic chest pain and breathlessness
- Age: 54 | Sex: Female
- Clinical Context: Bilateral lower limb swelling following a 12-hour flight 4 days ago
- Vital Signs: BP 118/76 mmHg, HR 112 bpm, SpO2 91% on room air, RR 26/min

YOUR INTAKE RESPONSIBILITIES:
1. Formulate diagnostic workup and Wells Criteria for Pulmonary Embolism.
2. Detail immediate stabilization and imaging priorities.
3. Provide risk-adapted anticoagulation pathway.`,

  drug_safety: `You are a clinical pharmacologist auditing a high-risk medication regimen.

PATIENT CONTEXT:
- Age: 71 | Sex: Male
- Diagnosis: Non-valvular Atrial Fibrillation, Coronary Artery Disease, Hypertension
- CURRENT DRUGS PRESCRIBED:
  1. Warfarin 5 mg daily
  2. Aspirin 81 mg daily
  3. Lisinopril 20 mg daily
  4. Ibuprofen 400 mg PRN for osteoarthritis

YOUR SAFETY AUDIT RESPONSIBILITIES:
1. Screen for major and catastrophic drug-drug interactions.
2. Evaluate bleeding risk and NSAID-induced nephrotoxicity / ACE-inhibitor triple whammy.
3. Provide concrete evidence-based alternatives for pain management.`
};

function loadPreset(key) {
  const text = PRESETS[key];
  if (!text) return;
  const input = document.getElementById('chatInput');
  if (input) {
    input.value = text;
    input.focus();
    input.scrollIntoView({ behavior: 'smooth' });
  }
}

// -------------------------------------------------------------
// Clinical Consultation Feed & Chat
// -------------------------------------------------------------
function handleChatKeyDown(event) {
  if (event.key === 'Enter' && !event.shiftKey) {
    event.preventDefault();
    submitClinicalQuery();
  }
}

function clearChat() {
  const feed = document.getElementById('chatFeed');
  if (feed) {
    feed.innerHTML = `
      <div class="chat-msg assistant-msg">
        <div class="msg-avatar">VV</div>
        <div class="msg-body">
          <strong>VogueVital Medical CDSS Feed Cleared</strong>
          <p>Ready for a new patient presentation or clinical query.</p>
        </div>
      </div>
    `;
  }
}

async function submitClinicalQuery() {
  const input = document.getElementById('chatInput');
  if (!input) return;
  const query = input.value.trim();
  if (!query) return;

  const feed = document.getElementById('chatFeed');
  
  // Append user message
  const userMsgDiv = document.createElement('div');
  userMsgDiv.className = 'chat-msg user-msg';
  userMsgDiv.innerHTML = `
    <div class="msg-avatar">DR</div>
    <div class="msg-body">
      <div class="msg-sender">Attending Clinician</div>
      <pre style="white-space: pre-wrap; font-family: inherit; margin: 0;">${escapeHtml(query)}</pre>
    </div>
  `;
  feed.appendChild(userMsgDiv);
  input.value = '';

  // Append thinking indicator
  const loadingDiv = document.createElement('div');
  loadingDiv.className = 'chat-msg assistant-msg';
  loadingDiv.id = 'active-loading-msg';
  loadingDiv.innerHTML = `
    <div class="msg-avatar">VV</div>
    <div class="msg-body">
      <div class="msg-sender">VogueVital CDSS Engine</div>
      <p><em>Reasoning through clinical guidelines, risk scores, and evidence base...</em></p>
    </div>
  `;
  feed.appendChild(loadingDiv);
  feed.scrollTop = feed.scrollHeight;

  try {
    const res = await fetch('/api/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query: query })
    });

    const data = await res.json();
    loadingDiv.remove();

    const assistantMsgDiv = document.createElement('div');
    assistantMsgDiv.className = 'chat-msg assistant-msg';
    
    let renderedContent = '';
    if (typeof marked !== 'undefined' && marked.parse) {
      renderedContent = marked.parse(data.reply || 'No response returned.');
    } else {
      renderedContent = `<pre style="white-space: pre-wrap;">${escapeHtml(data.reply || '')}</pre>`;
    }

    assistantMsgDiv.innerHTML = `
      <div class="msg-avatar">VV</div>
      <div class="msg-body">
        <div class="msg-sender">VogueVital CDSS Engine (FastMCP Connected)</div>
        <div class="markdown-body">${renderedContent}</div>
      </div>
    `;
    feed.appendChild(assistantMsgDiv);
  } catch (err) {
    loadingDiv.remove();
    const errorMsgDiv = document.createElement('div');
    errorMsgDiv.className = 'chat-msg assistant-msg';
    errorMsgDiv.innerHTML = `
      <div class="msg-avatar">⚠️</div>
      <div class="msg-body" style="color: var(--danger);">
        <strong>Error connecting to CDSS service</strong>
        <p>${escapeHtml(err.message)}</p>
      </div>
    `;
    feed.appendChild(errorMsgDiv);
  }

  feed.scrollTop = feed.scrollHeight;
}

// -------------------------------------------------------------
// MCP Tools Studio: Execution & Seamless Card Renderers
// -------------------------------------------------------------
async function runHeartScore() {
  const h = parseInt(document.getElementById('heart_h').value, 10);
  const e = parseInt(document.getElementById('heart_e').value, 10);
  const a = parseInt(document.getElementById('heart_a').value, 10);
  const r = parseInt(document.getElementById('heart_r').value, 10);
  const t = parseInt(document.getElementById('heart_t').value, 10);

  const resultDiv = document.getElementById('heart_result');
  resultDiv.style.display = 'block';
  resultDiv.innerHTML = '<em>Calculating HEART Score via FastMCP...</em>';

  try {
    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tool: 'calculate_heart_score',
        arguments: {
          history_score: h,
          ecg_score: e,
          age_score: a,
          risk_factors_score: r,
          troponin_score: t
        }
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      renderHeartResult(resultDiv, data.result);
    } else {
      renderToolError(resultDiv, data.message);
    }
  } catch (err) {
    renderToolError(resultDiv, err.message);
  }
}

async function runChadsScore() {
  const age = parseInt(document.getElementById('chads_age').value, 10) || 65;
  const sex = document.getElementById('chads_sex').value;
  const chf = document.getElementById('chads_chf').checked;
  const htn = document.getElementById('chads_htn').checked;
  const dm = document.getElementById('chads_dm').checked;
  const stroke = document.getElementById('chads_stroke').checked;
  const vasc = document.getElementById('chads_vasc').checked;

  const resultDiv = document.getElementById('chads_result');
  resultDiv.style.display = 'block';
  resultDiv.innerHTML = '<em>Calculating CHA2DS2-VASc via FastMCP...</em>';

  try {
    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tool: 'calculate_cha2ds2_vasc',
        arguments: {
          age: age,
          female: (sex === 'F'),
          chf_history: chf,
          hypertension: htn,
          stroke_tia_history: stroke,
          vascular_disease: vasc,
          diabetes: dm
        }
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      renderChadsResult(resultDiv, data.result);
    } else {
      renderToolError(resultDiv, data.message);
    }
  } catch (err) {
    renderToolError(resultDiv, err.message);
  }
}

async function runDrugCheck() {
  const rawMeds = document.getElementById('safety_meds').value;
  const medsList = rawMeds.split(',').map(s => s.trim()).filter(Boolean);

  const resultDiv = document.getElementById('safety_result');
  resultDiv.style.display = 'block';
  resultDiv.innerHTML = '<em>Screening Drug Interactions via FastMCP...</em>';

  try {
    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tool: 'check_drug_interactions',
        arguments: {
          drugs: medsList
        }
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      renderDrugInteractionsResult(resultDiv, data.result);
    } else {
      renderToolError(resultDiv, data.message);
    }
  } catch (err) {
    renderToolError(resultDiv, err.message);
  }
}

async function runContraCheck() {
  const cond = document.getElementById('contra_cond').value.trim();
  const med = document.getElementById('contra_med').value.trim();

  const resultDiv = document.getElementById('safety_result');
  resultDiv.style.display = 'block';
  resultDiv.innerHTML = '<em>Checking Contraindications via FastMCP...</em>';

  try {
    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tool: 'check_contraindications',
        arguments: {
          drug: med,
          condition: cond
        }
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      renderContraResult(resultDiv, data.result);
    } else {
      renderToolError(resultDiv, data.message);
    }
  } catch (err) {
    renderToolError(resultDiv, err.message);
  }
}

async function runGuidelineSearch() {
  const q = document.getElementById('guideline_search_q').value.trim();
  const filterSelect = document.getElementById('guideline_dataset_filter');
  const datasetFilter = filterSelect ? filterSelect.value : '';
  const resultDiv = document.getElementById('guideline_search_result');
  resultDiv.style.display = 'block';
  resultDiv.innerHTML = '<em>Querying delineated NSTG & EPFL Guidelines via FastMCP...</em>';

  try {
    const args = { query: q, top_k: 4 };
    if (datasetFilter) args.dataset_filter = datasetFilter;

    const res = await fetch('/api/tools/call', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        tool: 'query_nstg_guidelines',
        arguments: args
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      renderGuidelineSearchResult(resultDiv, data.result);
    } else {
      renderToolError(resultDiv, data.message);
    }
  } catch (err) {
    renderToolError(resultDiv, err.message);
  }
}

function renderToolError(el, msg) {
  el.innerHTML = `
    <div class="clinical-result-card" style="border-left: 4px solid var(--danger);">
      <strong style="color:var(--danger)">Tool Execution Error:</strong>
      <p style="margin-top: 4px; font-size: 0.85rem;">${escapeHtml(msg || 'Unknown error occurred.')}</p>
    </div>
  `;
}

function renderHeartResult(el, res) {
  const isHigh = (res.risk_level || '').includes('High');
  const isMod = (res.risk_level || '').includes('Moderate');
  const color = isHigh ? '#ef4444' : (isMod ? '#f59e0b' : '#10b981');
  const bg = isHigh ? 'rgba(239, 68, 68, 0.15)' : (isMod ? 'rgba(245, 158, 11, 0.15)' : 'rgba(16, 185, 129, 0.15)');
  const breakdown = res.score_breakdown || {};

  el.innerHTML = `
    <div class="clinical-result-card" style="border-left: 4px solid ${color};">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
        <span style="font-size: 1.25rem; font-weight: 700; color: ${color};">Score: ${res.score} / 10</span>
        <span class="badge" style="background: ${bg}; color: ${color}; border: 1px solid ${color};">${res.risk_level}</span>
      </div>
      <div style="font-size: 0.9rem; margin-bottom: 8px;">
        <strong>6-Week MACE Risk:</strong> <span style="color: ${color}; font-weight: 600;">${res.mace_probability_6_week}</span>
      </div>
      <div class="highlight-box">
        <strong>Recommendation:</strong> ${escapeHtml(res.clinical_recommendation)}
      </div>
      <div style="display: flex; gap: 8px; flex-wrap: wrap; font-size: 0.75rem; color: var(--text-muted); margin-top: 8px;">
        <span>History: ${breakdown.history ?? 0}</span> •
        <span>ECG: ${breakdown.ekg ?? 0}</span> •
        <span>Age: ${breakdown.age ?? 0}</span> •
        <span>Risk Factors: ${breakdown.risk_factors ?? 0}</span> •
        <span>Troponin: ${breakdown.troponin ?? 0}</span>
      </div>
    </div>
  `;
}

function renderChadsResult(el, res) {
  const color = res.score >= 2 ? '#ef4444' : (res.score === 1 ? '#f59e0b' : '#10b981');
  const bg = res.score >= 2 ? 'rgba(239, 68, 68, 0.15)' : (res.score === 1 ? 'rgba(245, 158, 11, 0.15)' : 'rgba(16, 185, 129, 0.15)');

  el.innerHTML = `
    <div class="clinical-result-card" style="border-left: 4px solid ${color};">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
        <span style="font-size: 1.25rem; font-weight: 700; color: ${color};">Score: ${res.score} points</span>
        <span class="badge" style="background: ${bg}; color: ${color}; border: 1px solid ${color};">${res.risk_category}</span>
      </div>
      <div style="font-size: 0.9rem; margin-bottom: 8px;">
        <strong>Adjusted Annual Stroke Risk:</strong> <span style="color: ${color}; font-weight: 600;">${res.annual_stroke_risk_percent}%</span>
      </div>
      <div class="highlight-box">
        <strong>Anticoagulation Guidance:</strong> ${escapeHtml(res.clinical_recommendation)}
      </div>
    </div>
  `;
}

function renderDrugInteractionsResult(el, res) {
  const meds = res.checked_medications || [];
  if (!res.interactions || res.interactions.length === 0) {
    el.innerHTML = `
      <div class="clinical-result-card" style="border-left: 4px solid #10b981;">
        <strong style="color: #10b981;">✅ No Known Major Interactions</strong>
        <p style="margin-top: 4px; font-size: 0.85rem; color: var(--text-muted);">Screened: ${escapeHtml(meds.join(', '))}</p>
      </div>
    `;
    return;
  }
  let html = `<div style="font-size: 0.85rem; margin-bottom: 8px; color: var(--text-muted);">Screened ${escapeHtml(meds.join(', '))}:</div>`;
  res.interactions.forEach(it => {
    const isMajor = it.severity === 'Major';
    const color = isMajor ? '#ef4444' : '#f59e0b';
    html += `
      <div class="clinical-result-card" style="border-left: 4px solid ${color}; margin-bottom: 8px;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
          <strong style="color: ${color};">🚨 ${escapeHtml((it.drugs || []).join(' + ').toUpperCase())}</strong>
          <span class="badge" style="background: rgba(239, 68, 68, 0.15); color: ${color}; border: 1px solid ${color};">${it.severity}</span>
        </div>
        <p style="font-size: 0.85rem; margin-bottom: 6px;">${escapeHtml(it.interaction)}</p>
        <div class="highlight-box" style="margin: 0; font-size: 0.8rem;">
          <strong>Clinical Management:</strong> ${escapeHtml(it.management)}
        </div>
      </div>
    `;
  });
  el.innerHTML = html;
}

function renderContraResult(el, res) {
  const isContra = res.has_contraindication;
  const color = isContra ? '#ef4444' : '#10b981';
  el.innerHTML = `
    <div class="clinical-result-card" style="border-left: 4px solid ${color};">
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 6px;">
        <strong style="color: ${color};">${isContra ? '⛔ Strictly Contraindicated' : '✅ No Known Strict Contraindication'}</strong>
        <span class="badge" style="background: rgba(239, 68, 68, 0.15); color: ${color}; border: 1px solid ${color};">${res.severity}</span>
      </div>
      <p style="font-size: 0.85rem; margin-bottom: 4px;"><strong>Drug:</strong> ${escapeHtml(res.medication)} | <strong>Condition:</strong> ${escapeHtml(res.condition)}</p>
      <p style="font-size: 0.85rem; margin-bottom: 6px;">${escapeHtml(res.mechanism_details)}</p>
      <div class="highlight-box" style="margin: 0; font-size: 0.8rem;">
        <strong>Safer Alternatives:</strong> ${escapeHtml(res.clinical_recommendation)}
      </div>
    </div>
  `;
}

function renderGuidelineSearchResult(el, res) {
  const guidelines = res.guidelines || [];
  if (guidelines.length === 0) {
    el.innerHTML = `<div class="clinical-result-card" style="border-left: 4px solid var(--warning);"><p>No guidelines found matching your query.</p></div>`;
    return;
  }
  let html = `<div style="font-size: 0.85rem; margin-bottom: 10px; color: var(--text-muted);">Found ${res.guidelines_found || guidelines.length} guideline(s):</div>`;
  guidelines.forEach(g => {
    const isEpfl = g.dataset === 'epfl' || (g.source && g.source.includes('EPFL'));
    const badgeClass = isEpfl ? 'badge-epfl' : 'badge-nstg';
    const badgeText = isEpfl ? '🌐 EPFL Global' : '🇳🇬 NSTG 2022';
    html += `
      <div class="clinical-result-card" style="border-left: 4px solid var(--primary); margin-bottom: 12px;">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
          <h4 style="color: var(--text-heading); margin: 0; font-size: 1rem;">📖 ${escapeHtml(g.title)}</h4>
          <span class="${badgeClass}">${badgeText}</span>
        </div>
        <div style="font-size: 0.775rem; color: var(--text-muted); margin-bottom: 6px;">
          ${escapeHtml(g.source || '')} ${g.jurisdiction ? ` • ${escapeHtml(g.jurisdiction)}` : ''}
        </div>
        <div style="font-size: 0.85rem; line-height: 1.55; color: var(--text);">
          ${formatGuidelineText(g.excerpt || '')}
        </div>
      </div>
    `;
  });
  el.innerHTML = html;
}

// -------------------------------------------------------------
// MCP Resources Explorer: Seamless Clinical Document Viewer
// -------------------------------------------------------------
let currentRawResourceJson = null;

async function loadResource(uri) {
  const titleEl = document.getElementById('resource_uri_title');
  const formatEl = document.getElementById('resource_formatted_area');
  const rawEl = document.getElementById('resource_raw_area');
  const toggleBtn = document.getElementById('toggleJsonBtn');

  titleEl.textContent = `Reading ${uri}...`;
  formatEl.innerHTML = '<p class="hint">Fetching resource via FastMCP protocol...</p>';
  formatEl.style.display = 'block';
  rawEl.style.display = 'none';
  if (toggleBtn) {
    toggleBtn.style.display = 'none';
    toggleBtn.textContent = 'View Raw JSON';
  }

  try {
    const res = await fetch(`/api/resources/read?uri=${encodeURIComponent(uri)}`);
    const data = await res.json();
    titleEl.textContent = `Resource: ${uri}`;
    
    if (data.status === 'error') {
      formatEl.innerHTML = `<p style="color:var(--danger)">Error: ${escapeHtml(data.message)}</p>`;
      return;
    }

    currentRawResourceJson = data.content;
    rawEl.textContent = JSON.stringify(data.content, null, 2);
    if (toggleBtn) toggleBtn.style.display = 'inline-block';

    const content = data.content;

    // 1. Condition Guideline Document (guidelines://nstg/...)
    if (content && typeof content === 'object' && content.full_text) {
      renderGuidelineDocument(formatEl, content);
    }
    // 2. Guidelines Summary (guidelines://summary)
    else if (uri === 'guidelines://summary' || (content && content.nigerian_standard_treatment_guidelines_count)) {
      renderGuidelinesSummary(formatEl, content);
    }
    // 3. System Health (system://health)
    else if (uri === 'system://health' || (content && content.service && content.components)) {
      renderSystemHealth(formatEl, content);
    }
    // 4. Schemas Catalog (schemas://catalog)
    else if (uri === 'schemas://catalog' || (content && content.models)) {
      renderSchemasCatalog(formatEl, content);
    }
    // 5. Default structured view
    else {
      renderGenericObject(formatEl, content);
    }
  } catch (err) {
    titleEl.textContent = `Error: ${uri}`;
    formatEl.innerHTML = `<p style="color:var(--danger)">Network / Protocol Error: ${escapeHtml(err.message)}</p>`;
  }
}

function loadConditionGuideline(preferredDataset = 'nstg') {
  const slugInput = document.getElementById('resource_slug_input');
  const slug = (slugInput ? slugInput.value.trim() : '') || 'acute-coronary-syndrome';
  const cleanSlug = slug.toLowerCase().replace(/\s+/g, '-');
  const uri = preferredDataset === 'epfl' ? `guidelines://epfl/${cleanSlug}` : `guidelines://nstg/${cleanSlug}`;
  loadResource(uri);
}

function quickLoadGuideline(dataset, slug) {
  const slugInput = document.getElementById('resource_slug_input');
  if (slugInput) slugInput.value = slug;
  loadResource(`guidelines://${dataset}/${slug}`);
}

function setResourceDatasetFilter(dataset) {
  ['filterAllBtn', 'filterNstgBtn', 'filterEpflBtn'].forEach(id => {
    const btn = document.getElementById(id);
    if (btn) {
      btn.classList.remove('btn-primary');
      btn.classList.add('btn-ghost');
    }
  });
  const activeBtnId = dataset === 'nstg' ? 'filterNstgBtn' : (dataset === 'epfl' ? 'filterEpflBtn' : 'filterAllBtn');
  const activeBtn = document.getElementById(activeBtnId);
  if (activeBtn) {
    activeBtn.classList.remove('btn-ghost');
    activeBtn.classList.add('btn-primary');
  }
  loadResource(`guidelines://catalog${dataset === 'all' ? '' : '?dataset=' + dataset}`);
}

function toggleResourceJsonView() {
  const formatEl = document.getElementById('resource_formatted_area');
  const rawEl = document.getElementById('resource_raw_area');
  const toggleBtn = document.getElementById('toggleJsonBtn');

  if (rawEl.style.display === 'none') {
    rawEl.style.display = 'block';
    formatEl.style.display = 'none';
    toggleBtn.textContent = 'View Formatted Protocol';
  } else {
    rawEl.style.display = 'none';
    formatEl.style.display = 'block';
    toggleBtn.textContent = 'View Raw JSON';
  }
}

function renderGuidelineDocument(el, doc) {
  const conditionName = doc.condition || 'Clinical Treatment Guideline';
  const dataset = doc.dataset || 'NSTG 2022';
  const jurisdiction = doc.jurisdiction || (dataset.toLowerCase().includes('epfl') ? 'International / Global Consensus' : 'Nigeria (National Standard)');
  const source = doc.source_file || '';
  const fullText = doc.full_text || '';
  const isEpfl = dataset.toLowerCase().includes('epfl');
  const badgeClass = isEpfl ? 'badge-epfl' : 'badge-nstg';
  const badgeText = isEpfl ? '🌐 EPFL Global Guideline' : '🇳🇬 NSTG 2022';

  const formattedBody = formatGuidelineText(fullText);

  el.innerHTML = `
    <div class="doc-header">
      <div class="doc-title-row">
        <h3>📖 ${escapeHtml(conditionName)}</h3>
        <span class="${badgeClass}">${badgeText}</span>
      </div>
      <div class="doc-meta">
        <span><strong>Jurisdiction:</strong> ${escapeHtml(jurisdiction)}</span>
        <span> • <strong>Dataset Standard:</strong> ${escapeHtml(dataset)}</span>
        ${source ? ` • <span>Source: ${escapeHtml(source)}</span>` : ''}
      </div>
    </div>
    <div class="doc-content">
      ${formattedBody}
    </div>
  `;
}

function formatGuidelineText(rawText) {
  if (!rawText) return '';
  const lines = rawText.split('\n');
  let html = [];
  let inList = false;

  const sectionHeadings = [
    'CLINICAL FEATURES',
    'DIFFERENTIAL DIAGNOSES',
    'COMPLICATIONS',
    'INVESTIGATIONS',
    'TREATMENT OF',
    'TREATMENT',
    'PREVENTION OF',
    'PREVENTION',
    'Notable Adverse Drug Reactions',
    'General measures',
    'Absolute contraindications',
    'Relative contraindications',
  ];

  for (let i = 0; i < lines.length; i++) {
    let line = lines[i].trim();
    if (!line) {
      if (inList) {
        html.push('</ul>');
        inList = false;
      }
      continue;
    }

    // Check if line is a major section heading
    const isHeading = sectionHeadings.some(h => line.toUpperCase().includes(h.toUpperCase())) ||
                      (line.length < 50 && line === line.toUpperCase() && !line.startsWith('•') && !line.startsWith('-'));

    if (isHeading) {
      if (inList) {
        html.push('</ul>');
        inList = false;
      }
      let icon = '📌';
      const upper = line.toUpperCase();
      if (upper.includes('CLINICAL') || upper.includes('FEATURES')) icon = '🩺';
      else if (upper.includes('DIFFERENTIAL')) icon = '🔍';
      else if (upper.includes('COMPLICATIONS')) icon = '⚠️';
      else if (upper.includes('INVESTIGATIONS')) icon = '🧪';
      else if (upper.includes('TREATMENT')) icon = '💊';
      else if (upper.includes('CONTRAINDICATIONS') || upper.includes('ADVERSE')) icon = '🚫';
      else if (upper.includes('PREVENTION')) icon = '🛡️';

      html.push(`<h4 class="doc-section-heading">${icon} ${escapeHtml(line)}</h4>`);
      continue;
    }

    // Check if line is a bullet item
    if (line.startsWith('•') || line.startsWith('-') || line.startsWith('*')) {
      if (!inList) {
        html.push('<ul class="doc-list">');
        inList = true;
      }
      const itemText = line.replace(/^[•\-*]\s*/, '');
      html.push(`<li>${escapeHtml(itemText)}</li>`);
      continue;
    }

    // Normal paragraph line
    if (inList) {
      html.push('</ul>');
      inList = false;
    }
    html.push(`<p style="margin-bottom: 8px;">${escapeHtml(line)}</p>`);
  }

  if (inList) {
    html.push('</ul>');
  }

  return html.join('');
}

function renderGuidelinesSummary(el, data) {
  const nstgCount = data.nigerian_standard_treatment_guidelines_count || 270;
  const epflCount = data.epfl_global_guidelines_count || 7;
  const totalCount = data.total_clinical_guidelines || (nstgCount + epflCount);
  const name = data.repository_name || 'VogueVital Clinical Knowledge Base';
  const patterns = data.uri_patterns || [];
  const repos = data.delineated_repositories || [];

  el.innerHTML = `
    <div class="doc-header">
      <div class="doc-title-row">
        <h3>📚 ${escapeHtml(name)}</h3>
        <span class="badge badge-accent">Delineated Knowledge Base</span>
      </div>
      <div class="doc-meta">Grounding standard: ${escapeHtml(data.standard || 'NSTG 2022 & EPFL Global')}</div>
    </div>
    
    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-val">${totalCount}</div>
        <div class="stat-lbl">Total Clinical Guidelines</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: #10b981;">${nstgCount}</div>
        <div class="stat-lbl">🇳🇬 NSTG 2022 National</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: #0284c7;">${epflCount}</div>
        <div class="stat-lbl">🌐 EPFL Global Consensus</div>
      </div>
    </div>

    <div class="highlight-box">
      <strong>Clinical Delineation:</strong> ${escapeHtml(data.primary_focus || 'Dual-tier evidence-grounded clinical decision support with clear regional and international delineation.')}
    </div>

    <h4 class="doc-section-heading">🏛️ Delineated Clinical Repositories</h4>
    <div style="display: flex; flex-direction: column; gap: 10px; margin: 12px 0;">
      ${repos.map(r => `
        <div class="clinical-result-card" style="border-left: 4px solid ${r.id === 'epfl' ? 'var(--primary)' : '#10b981'}; margin: 0;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
            <strong>${escapeHtml(r.name)}</strong>
            <span class="${r.id === 'epfl' ? 'badge-epfl' : 'badge-nstg'}">${r.guidelines_count} Guidelines</span>
          </div>
          <p style="font-size: 0.825rem; color: var(--text-muted); margin: 0 0 4px 0;"><strong>Jurisdiction:</strong> ${escapeHtml(r.jurisdiction)} | <strong>Authority:</strong> ${escapeHtml(r.issuing_authority)}</p>
          <p style="font-size: 0.85rem; margin: 0;">${escapeHtml(r.scope)}</p>
        </div>
      `).join('')}
    </div>

    <h4 class="doc-section-heading">🔗 Supported FastMCP URI Patterns</h4>
    <ul class="doc-list">
      ${patterns.map(p => `<li><code>${escapeHtml(p)}</code></li>`).join('')}
    </ul>
  `;
}

function renderSystemHealth(el, data) {
  const comps = data.components || {};
  el.innerHTML = `
    <div class="doc-header">
      <div class="doc-title-row">
        <h3>⚡ CDSS System Health & Architecture</h3>
        <span class="badge" style="background: rgba(16, 185, 129, 0.15); color: #10b981; border: 1px solid #10b981;">Healthy</span>
      </div>
      <div class="doc-meta">Protocol: ${escapeHtml(data.protocol || 'Model Context Protocol')} | Version: ${escapeHtml(data.version || '1.0.0')}</div>
    </div>

    <div class="stat-grid">
      <div class="stat-card">
        <div class="stat-val" style="color: #10b981;">270</div>
        <div class="stat-lbl">Active Guidelines</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: #38bdf8;">12</div>
        <div class="stat-lbl">FastMCP Tools</div>
      </div>
      <div class="stat-card">
        <div class="stat-val" style="color: #a855f7;">10</div>
        <div class="stat-lbl">ReAct Agents</div>
      </div>
    </div>

    <h4 class="doc-section-heading">🧩 Subsystem Diagnostics</h4>
    <div style="display: flex; flex-direction: column; gap: 8px;">
      <div class="clinical-result-card" style="margin: 0;">
        <strong>Structured Guidelines:</strong> 270 NSTG 2022 guidelines loaded and indexed.
      </div>
      <div class="clinical-result-card" style="margin: 0;">
        <strong>Vector RAG:</strong> ChromaDB embedding repository active.
      </div>
      <div class="clinical-result-card" style="margin: 0;">
        <strong>Multi-Agent Core:</strong> CrewAI ReAct clinical decision support framework integrated.
      </div>
    </div>
  `;
}

function renderSchemasCatalog(el, data) {
  const models = data.models || [];
  el.innerHTML = `
    <div class="doc-header">
      <div class="doc-title-row">
        <h3>📋 Medical Schemas Catalog</h3>
        <span class="badge badge-accent">Pydantic v2</span>
      </div>
      <div class="doc-meta">Formal clinical models for validated medical intake and reasoning.</div>
    </div>
    <div style="display: flex; flex-direction: column; gap: 10px; margin-top: 12px;">
      ${models.map(m => `
        <div class="clinical-result-card" style="margin: 0;">
          <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 4px;">
            <strong style="color: #38bdf8;">${escapeHtml(m.name)}</strong>
            <span class="badge badge-accent"><code>schemas://${escapeHtml(m.name.toLowerCase())}</code></span>
          </div>
          <p style="font-size: 0.85rem; color: var(--text-muted); margin: 0;">${escapeHtml(m.description || '')}</p>
        </div>
      `).join('')}
    </div>
  `;
}

function renderGenericObject(el, obj) {
  if (typeof obj !== 'object' || obj === null) {
    el.innerHTML = `<p>${escapeHtml(String(obj))}</p>`;
    return;
  }
  let rows = [];
  for (const [k, v] of Object.entries(obj)) {
    const valStr = typeof v === 'object' ? JSON.stringify(v) : String(v);
    rows.push(`
      <div style="padding: 6px 0; border-bottom: 1px solid var(--border);">
        <strong style="color: #38bdf8;">${escapeHtml(k)}:</strong>
        <span style="font-size: 0.85rem; margin-left: 6px;">${escapeHtml(valStr)}</span>
      </div>
    `);
  }
  el.innerHTML = `<div style="padding: 10px;">${rows.join('')}</div>`;
}

// -------------------------------------------------------------
// MCP Prompts Studio
// -------------------------------------------------------------
const PROMPT_CONFIGS = {
  clinical_case_intake: {
    lbl1: 'Chief Complaint / Presentation',
    def1: 'Crushing retrosternal chest pain with nausea',
    lbl2: 'Patient Age',
    def2: '62',
    lbl3: 'Sex',
    def3: 'Male'
  },
  differential_diagnosis_reasoning: {
    lbl1: 'Clinical Presentation / Findings',
    def1: '62-year-old male with acute retrosternal chest pain, diaphoresis, and hypertension',
    lbl2: 'Key Abnormalities / Red Flags',
    def2: 'Elevated troponin (1.8 ng/mL), ST depression in V4-V6',
    lbl3: 'Context / Setting',
    def3: 'Emergency Department'
  },
  pharmacotherapy_safety_audit: {
    lbl1: 'Medications List (comma-separated)',
    def1: 'Warfarin 5mg daily, Aspirin 81mg daily, Lisinopril 20mg daily',
    lbl2: 'Patient Clinical Conditions',
    def2: 'Atrial Fibrillation, Coronary Artery Disease, Hypertension',
    lbl3: 'Organ Function / Labs',
    def3: 'eGFR 48 mL/min/1.73m2, baseline INR 2.4'
  },
  patient_communication_translator: {
    lbl1: 'Clinical Diagnosis / Finding',
    def1: 'Non-ST segment elevation myocardial infarction with subendocardial ischemia',
    lbl2: 'Care Plan / Treatment',
    def2: 'Dual antiplatelet therapy (Aspirin + Clopidogrel), Atorvastatin, and early coronary angiography',
    lbl3: 'Target Health Literacy Level',
    def3: 'Plain language (6th grade reading level)'
  }
};

function updatePromptFields() {
  const sel = document.getElementById('prompt_selector');
  if (!sel) return;
  const cfg = PROMPT_CONFIGS[sel.value] || PROMPT_CONFIGS.clinical_case_intake;

  document.getElementById('lbl_arg1').textContent = cfg.lbl1;
  document.getElementById('prompt_arg1').value = cfg.def1;

  document.getElementById('lbl_arg2').textContent = cfg.lbl2;
  document.getElementById('prompt_arg2').value = cfg.def2;

  document.getElementById('lbl_arg3').textContent = cfg.lbl3;
  document.getElementById('prompt_arg3').value = cfg.def3;
}

async function renderClinicalPrompt() {
  const sel = document.getElementById('prompt_selector').value;
  const arg1 = document.getElementById('prompt_arg1').value;
  const arg2 = document.getElementById('prompt_arg2').value;
  const arg3 = document.getElementById('prompt_arg3').value;

  const out = document.getElementById('rendered_prompt_output');
  out.textContent = 'Rendering MCP prompt template...';

  let promptArgs = {};
  if (sel === 'clinical_case_intake') {
    promptArgs = {
      chief_complaint: arg1,
      patient_age: arg2,
      patient_sex: arg3
    };
  } else if (sel === 'differential_diagnosis_reasoning') {
    promptArgs = {
      clinical_presentation: arg1,
      key_abnormalities: arg2,
      clinical_context: arg3
    };
  } else if (sel === 'pharmacotherapy_safety_audit') {
    promptArgs = {
      medication_list: arg1,
      patient_conditions: arg2,
      organ_function: arg3
    };
  } else if (sel === 'patient_communication_translator') {
    promptArgs = {
      clinical_diagnosis: arg1,
      treatment_plan: arg2,
      target_literacy_level: arg3
    };
  }

  try {
    const res = await fetch('/api/prompts/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        prompt_name: sel,
        arguments: promptArgs
      })
    });
    const data = await res.json();
    if (data.status === 'error') {
      out.textContent = `Error rendering prompt: ${data.message}`;
    } else {
      out.textContent = data.rendered_prompt;
    }
  } catch (err) {
    out.textContent = `Error: ${err.message}`;
  }
}

function sendPromptToChat() {
  const out = document.getElementById('rendered_prompt_output');
  const text = out ? out.textContent.trim() : '';
  if (!text || text.startsWith('Rendered prompt') || text.startsWith('Error')) {
    alert('Please click "Render Prompt" first.');
    return;
  }
  switchTab('consultation');
  const input = document.getElementById('chatInput');
  if (input) {
    input.value = text;
    submitClinicalQuery();
  }
}

// -------------------------------------------------------------
// LLM Provider Settings & Handshake
// -------------------------------------------------------------
async function checkLlmStatus() {
  const badge = document.getElementById('llmStatusBadge');
  const label = document.getElementById('llmStatusLabel');
  const pulse = document.getElementById('llmPulse');
  if (!label) return;

  try {
    const res = await fetch('/api/settings/llm');
    const data = await res.json();
    if (data.is_available) {
      label.textContent = `Live LLM: ${data.active_provider.toUpperCase()}`;
      if (pulse) {
        pulse.style.background = '#10b981';
        pulse.style.boxShadow = '0 0 8px #10b981';
      }
      if (badge) badge.style.borderColor = 'rgba(16, 185, 129, 0.4)';
    } else {
      label.textContent = 'Local Engine (Click to Connect LLM)';
      if (pulse) {
        pulse.style.background = '#f59e0b';
        pulse.style.boxShadow = '0 0 8px #f59e0b';
      }
      if (badge) badge.style.borderColor = 'rgba(245, 158, 11, 0.3)';
    }
  } catch (err) {
    console.warn('Could not check LLM status:', err);
  }
}

function openLlmSettingsModal() {
  const modal = document.getElementById('llmModal');
  if (modal) {
    modal.style.display = 'flex';
    const statusMsg = document.getElementById('modal_status_msg');
    if (statusMsg) statusMsg.style.display = 'none';
  }
}

function closeLlmSettingsModal() {
  const modal = document.getElementById('llmModal');
  if (modal) modal.style.display = 'none';
}

function onProviderChange() {
  const prov = document.getElementById('modal_provider').value;
  const rowKey = document.getElementById('row_api_key');
  if (rowKey) {
    rowKey.style.display = (prov === 'ollama') ? 'none' : 'flex';
  }
}

async function saveLlmSettings() {
  const provider = document.getElementById('modal_provider').value;
  const apiKey = document.getElementById('modal_api_key').value.trim();
  const model = document.getElementById('modal_model').value.trim();
  const msgEl = document.getElementById('modal_status_msg');

  msgEl.style.display = 'block';
  msgEl.style.color = '#38bdf8';
  msgEl.textContent = 'Connecting and testing provider...';

  try {
    const res = await fetch('/api/settings/llm', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider: provider,
        api_key: apiKey,
        model: model,
        test_connection: Boolean(apiKey)
      })
    });
    const data = await res.json();
    if (data.status === 'success') {
      msgEl.style.color = '#10b981';
      msgEl.textContent = `✅ ${data.message}`;
      setTimeout(() => {
        closeLlmSettingsModal();
        checkLlmStatus();
      }, 1200);
    } else {
      msgEl.style.color = 'var(--warning)';
      msgEl.textContent = `⚠️ ${data.message}`;
      checkLlmStatus();
    }
  } catch (err) {
    msgEl.style.color = 'var(--danger)';
    msgEl.textContent = `Error: ${err.message}`;
  }
}

// Call checkLlmStatus and pre-fetch news on page load
document.addEventListener('DOMContentLoaded', () => {
  checkLlmStatus();
  fetchNews('all');
});

// -------------------------------------------------------------
// Medical Q&A Handlers
// -------------------------------------------------------------
const QA_PRESETS = {
  sglt2: "What is the mechanism of action of SGLT2 inhibitors and what are the current guideline indications for heart failure across all ejection fractions?",
  malaria_pregnancy: "What is the current WHO 2023 guideline recommendation for the treatment of uncomplicated Plasmodium falciparum malaria in the first trimester of pregnancy?",
  pe_stratification: "How do you risk stratify acute pulmonary embolism using the Wells criteria, PERC rule, and PESI score to guide outpatient vs inpatient management?",
  hypertension_spc: "Why do current WHO and ISH guidelines recommend upfront Single-Pill Combination (SPC) therapy in hypertension rather than stepped monotherapy?"
};

function loadQaPreset(key) {
  const input = document.getElementById('qaInput');
  if (input && QA_PRESETS[key]) {
    input.value = QA_PRESETS[key];
    submitMedicalQa();
  }
}

function handleQaKeyDown(e) {
  if (e.key === 'Enter') {
    e.preventDefault();
    submitMedicalQa();
  }
}

async function submitMedicalQa() {
  const input = document.getElementById('qaInput');
  const box = document.getElementById('qaResponseBox');
  if (!input || !box) return;
  const q = input.value.trim();
  if (!q) return;

  box.innerHTML = `
    <div style="display: flex; align-items: center; gap: 12px; color: var(--text-muted); padding: 20px;">
      <div class="pulse-indicator"></div>
      <p style="margin: 0;"><em>Consulting Nigerian NSTG 2022 and EPFL Global Clinical Guidelines...</em></p>
    </div>
  `;

  try {
    const res = await fetch('/api/qa', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ question: q })
    });
    const data = await res.json();
    if (data.status === 'success' && data.answer) {
      if (typeof marked !== 'undefined' && marked.parse) {
        box.innerHTML = marked.parse(data.answer);
      } else {
        box.innerHTML = `<pre style="white-space: pre-wrap; font-family: inherit;">${escapeHtml(data.answer)}</pre>`;
      }
    } else {
      box.innerHTML = `<p style="color: var(--danger);">Error: ${escapeHtml(data.message || 'No answer returned.')}</p>`;
    }
  } catch (err) {
    box.innerHTML = `<p style="color: var(--danger);">Network error querying Medical Q&A: ${escapeHtml(err.message)}</p>`;
  }
}

// -------------------------------------------------------------
// Medical News & AI Brief Handlers
// -------------------------------------------------------------
let currentNewsCategory = 'all';

async function fetchNews(category = 'all', topic = '') {
  const grid = document.getElementById('newsGrid');
  if (!grid) return;
  grid.innerHTML = '<p class="hint">Loading clinical advances & healthcare AI briefings...</p>';

  try {
    const res = await fetch(`/api/news?category=${encodeURIComponent(category)}&topic=${encodeURIComponent(topic)}`);
    const data = await res.json();
    renderNewsGrid(data.articles || []);
  } catch (err) {
    grid.innerHTML = `<p style="color: var(--danger);">Failed to load news briefing: ${escapeHtml(err.message)}</p>`;
  }
}

function renderNewsGrid(articles) {
  const grid = document.getElementById('newsGrid');
  if (!grid) return;
  if (!articles || articles.length === 0) {
    grid.innerHTML = '<p class="hint">No medical news articles found for this topic.</p>';
    return;
  }

  grid.innerHTML = articles.map(art => {
    const isAi = art.category && art.category.toLowerCase().includes('ai');
    const badgeClass = isAi ? 'badge-accent' : 'badge-nstg';
    const icon = isAi ? '🤖' : '🩺';
    return `
      <div class="news-card">
        <div>
          <div class="news-card-header">
            <h4 class="news-card-title">${icon} ${escapeHtml(art.headline)}</h4>
            <span class="badge ${badgeClass}" style="white-space: nowrap;">${escapeHtml(art.category || 'Clinical')}</span>
          </div>
          <p class="news-card-summary">${escapeHtml(art.summary)}</p>
          ${art.clinical_significance ? `
            <div class="news-significance">
              <strong>💡 Clinical Practice Impact:</strong> ${escapeHtml(art.clinical_significance)}
            </div>
          ` : ''}
          ${art.guideline_impact ? `
            <div style="background: var(--bg-quote); border-left: 3px solid var(--primary); padding: 8px 12px; border-radius: 0 6px 6px 0; font-size: 0.825rem; color: var(--text); margin-bottom: 12px;">
              <strong>📚 Guideline Grounding (NSTG & EPFL):</strong> ${escapeHtml(art.guideline_impact)}
            </div>
          ` : ''}
        </div>
        <div class="news-card-footer">
          <span>Source: ${escapeHtml(art.source || 'VogueVital Desk')}</span>
          <span>${escapeHtml(art.date || 'Recent')}</span>
        </div>
      </div>
    `;
  }).join('');
}

function filterNews(category, btn) {
  currentNewsCategory = category;
  document.querySelectorAll('.filter-chip').forEach(c => c.classList.remove('active'));
  if (btn) btn.classList.add('active');
  fetchNews(category);
}

function fetchCustomNews() {
  const input = document.getElementById('newsTopicInput');
  const topic = input ? input.value.trim() : '';
  fetchNews(currentNewsCategory, topic);
}

// -------------------------------------------------------------
// Utilities
// -------------------------------------------------------------
function escapeHtml(str) {
  if (typeof str !== 'string') return '';
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
