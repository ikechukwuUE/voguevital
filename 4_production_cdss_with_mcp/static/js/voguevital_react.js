/* VogueVital Medical CDSS — Minimal, Clinician-First React 18 UI */
(function () {
  const { useState, useEffect, useRef, useCallback } = React;
  const html = htm.bind(React.createElement);
  let csrfToken = "";

  function cleanLatexMath(text) {
    // Convert inline/block LaTeX like $\geq 140/90$ into clean Unicode medical notation
    const replacements = [
      [/\\geq\b|\\ge\b/g, "≥"],
      [/\\leq\b|\\le\b/g, "≤"],
      [/\\neq\b|\\ne\b/g, "≠"],
      [/\\approx\b/g, "≈"],
      [/\\pm\b/g, "±"],
      [/\\times\b/g, "×"],
      [/\\rightarrow\b|\\to\b/g, "→"],
      [/\\leftarrow\b/g, "←"],
      [/\\alpha\b/g, "α"],
      [/\\beta\b/g, "β"],
      [/\\mu\b/g, "μ"],
      [/\\degree\b|\^\\circ/g, "°"],
      [/\\text\{([^}]*)\}/g, "$1"],
      [/\\mathrm\{([^}]*)\}/g, "$1"],
    ];
    let out = String(text || "");
    // Strip $$...$$ and $...$ math wrappers (preserving currency like $100)
    out = out.replace(/\$\$([\s\S]+?)\$\$/g, "$1");
    out = out.replace(/\$(?!\d+(?:[.,]\d+)?\b)([^$\n]+?)\$/g, "$1");
    for (const [pat, rep] of replacements) {
      out = out.replace(pat, rep);
    }
    return out;
  }

  function renderMarkdown(mdText) {
    const raw = cleanLatexMath(String(mdText || ""));
    if (window.marked && typeof window.marked.parse === "function") {
      return { __html: window.marked.parse(raw, { breaks: true, gfm: true }) };
    }
    return {
      __html: raw
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")
        .replace(/\n/g, "<br/>"),
    };
  }

  async function apiJson(url, options) {
    const requestOptions = { ...options };
    const method = String(requestOptions.method || "GET").toUpperCase();
    const headers = new Headers(requestOptions.headers || {});
    if (csrfToken && !["GET", "HEAD", "OPTIONS"].includes(method)) {
      headers.set("X-CSRF-Token", csrfToken);
    }
    requestOptions.headers = headers;
    requestOptions.credentials = "same-origin";
    const res = await fetch(url, requestOptions);
    const data = await res.json();
    if (!res.ok && data && data.message) {
      throw new Error(data.message);
    }
    return data;
  }

  const CLINICAL_PRESETS = [
    {
      label: "STEMI",
      query:
        "58-year-old male with diabetes and hypertension presenting with 2 hours of crushing substernal chest pain radiating to left arm, diaphoresis, BP 102/68, HR 104, ST elevation in V2-V4. Immediate ACS management?",
    },
    {
      label: "Preterm RDS",
      query:
        "1.9kg preterm LBW baby first twin, unbooked G3P2+1 mother with ?abruptio placentae. Dyspneic, RR 70/min, intercostal/subcostal recessions, on bubble CPAP. FBC: PCV 33%, TWBC 14,000/uL, platelets 123,000. Best management?",
    },
    {
      label: "Severe Malaria",
      query:
        "26-year-old G2P1 at 28 weeks gestation with high fever, prostration, jaundice, parasitaemia +++. First-line antimalarial and supportive regimen?",
    },
    {
      label: "Septic Shock",
      query:
        "64-year-old female with urosepsis, temp 39.2C, BP 82/50 despite 1L crystalloid, lactate 4.6 mmol/L. 1-hour Surviving Sepsis & NSTG management?",
    },
  ];

  const QA_PRESETS = [
    "SGLT2 inhibitors in Type 2 Diabetes",
    "First-line hypertension: NSTG vs WHO",
    "IV Artesunate to oral ACT transition",
    "GINA 2024 asthma controller therapy",
  ];

  function sectionAccentClass(heading) {
    const h = heading.toLowerCase();
    if (h.includes("risk") || h.includes("red flag") || h.includes("🚨")) return "cdss-red";
    if (h.includes("safety") || h.includes("contraindication") || h.includes("⚠️")) return "cdss-amber";
    if (h.includes("action") || h.includes("workup") || h.includes("✅")) return "cdss-green";
    if (h.includes("guideline") || h.includes("📚")) return "cdss-purple";
    return "cdss-blue";
  }

  function ClinicalMessageBody({ text }) {
    let raw = String(text || "").trim();
    // Normalize NSTG-style standalone uppercase headings (e.g., INTRODUCTION, CLINICAL FEATURES) into ## headings
    raw = raw.replace(/\n([A-Z][A-Z0-9\s,&/-]{3,50})\n/g, "\n## $1\n");

    // Split on ## or ### headings
    let parts = raw.split(/\n(?=##\s+)/);
    if (!parts.some((p) => p.trim().startsWith("## "))) {
      parts = raw.split(/\n(?=###\s+)/);
    }

    const intro = [];
    const cards = [];
    parts.forEach((part) => {
      const trimmed = part.trim();
      if (trimmed.startsWith("## ") || trimmed.startsWith("### ")) {
        const prefixLen = trimmed.startsWith("### ") ? 4 : 3;
        const nl = trimmed.indexOf("\n");
        const title = nl === -1 ? trimmed.slice(prefixLen) : trimmed.slice(prefixLen, nl).trim();
        const body = nl === -1 ? "" : trimmed.slice(nl + 1).trim();
        if (title || body) cards.push({ title, body });
      } else if (trimmed) {
        intro.push(trimmed);
      }
    });

    if (cards.length === 0) {
      return html`
        <div className="cdss-card cdss-blue">
          <div className="markdown-body" dangerouslySetInnerHTML=${renderMarkdown(raw)}></div>
        </div>
      `;
    }

    return html`
      <div className="cdss-structured">
        ${intro.length > 0 &&
        html`<div className="markdown-body cdss-intro" dangerouslySetInnerHTML=${renderMarkdown(intro.join("\n\n"))}></div>`}
        <div className="cdss-cards-grid">
          ${cards.map(
            (c, idx) => html`
              <div key=${idx} className=${`cdss-card ${sectionAccentClass(c.title)}`}>
                <div className="cdss-card-title">${c.title}</div>
                <div className="markdown-body" dangerouslySetInnerHTML=${renderMarkdown(c.body)}></div>
              </div>
            `
          )}
        </div>
      </div>
    `;
  }

  function MetricCard({ label, value, sub, accent }) {
    return html`
      <div className="ds-kpi-card" style=${accent ? { borderTop: `3px solid ${accent}` } : {}}>
        <div className="ds-kpi-label">${label}</div>
        <div className="ds-kpi-value">${value}</div>
        ${sub && html`<div className="ds-kpi-sub">${sub}</div>`}
      </div>
    `;
  }

  function SourceBarChart({ breakdown, total }) {
    const entries = Object.entries(breakdown || {}).sort((a, b) => b[1] - a[1]);
    if (!entries.length) return html`<div className="ds-empty">No EPFL records indexed yet.</div>`;
    const maxVal = Math.max(...entries.map((e) => e[1]), 1);
    return html`
      <div className="ds-bar-list">
        ${entries.map(([name, count]) => {
          const pct = Math.round((count / maxVal) * 100);
          const share = total ? ((count / total) * 100).toFixed(1) : "0.0";
          return html`
            <div className="ds-bar-row" key=${name}>
              <div className="ds-bar-meta">
                <span className="ds-bar-name">${name}</span>
                <span className="ds-bar-count">${count.toLocaleString()} (${share}%)</span>
              </div>
              <div className="ds-bar-track">
                <div className="ds-bar-fill" style=${{ width: `${pct}%` }}></div>
              </div>
            </div>
          `;
        })}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 1. Clinical Consultation
  // ---------------------------------------------------------------------------
  function ConsultationView({ activeConvId, onConversationChange, onConversationsUpdated }) {
    const welcomeMsg = {
      role: "assistant",
      sender: "VogueVital CDSS",
      text: "Ready. Enter a patient case or pick a preset — grounded in **🇳🇬 NSTG 2022** & **🌐 EPFL Global**.",
    };
    const [messages, setMessages] = useState([welcomeMsg]);
    const [query, setQuery] = useState("");
    const [loading, setLoading] = useState(false);
    const [showVitals, setShowVitals] = useState(false);
    const [copiedIdx, setCopiedIdx] = useState(null);
    const [activeTrace, setActiveTrace] = useState(null);
    const [vitals, setVitals] = useState({ age: "", sex: "", bp: "", hr: "", spo2: "", temp: "", allergies: "" });

    // Multimodal Vision (Report OCR) state
    const [attachedImg, setAttachedImg] = useState(null); // { dataUrl, name, mime }
    const [extractingImg, setExtractingImg] = useState(false);
    const fileInputRef = useRef(null);

    // Voice-to-Voice state
    const [voiceMode, setVoiceMode] = useState(false);
    const [recording, setRecording] = useState(false);
    const [transcribing, setTranscribing] = useState(false);
    const [speakingIdx, setSpeakingIdx] = useState(null);
    const [liveTraces, setLiveTraces] = useState([]);
    const mediaRecRef = useRef(null);
    const audioChunksRef = useRef([]);
    const audioPlayerRef = useRef(null);
    const feedRef = useRef(null);

    function extractClinicalChips(text) {
      const chips = [];
      const s = String(text || "");
      const bp = s.match(/bp\s*[-:=]?\s*(\d{2,3})\/(\d{2,3})/i);
      if (bp) {
        const sbp = Number(bp[1]);
        chips.push({ label: `BP ${bp[1]}/${bp[2]}`, level: sbp < 90 || sbp >= 180 ? "high" : sbp >= 140 ? "mod" : "low" });
      }
      const spo2 = s.match(/spo2\s*[-:=]?\s*(\d{2,3})\s*%?/i);
      if (spo2) {
        const v = Number(spo2[1]);
        chips.push({ label: `SpO₂ ${v}%`, level: v < 90 ? "high" : v < 94 ? "mod" : "low" });
      }
      const rr = s.match(/\brr\s*[-:=]?\s*(\d{1,3})/i);
      if (rr) {
        const v = Number(rr[1]);
        chips.push({ label: `RR ${v}/m`, level: v >= 60 || v >= 28 ? "high" : v >= 22 ? "mod" : "low" });
      }
      const hr = s.match(/\bhr\s*[-:=]?\s*(\d{2,3})/i);
      if (hr) {
        const v = Number(hr[1]);
        chips.push({ label: `HR ${v}`, level: v >= 130 || v < 50 ? "high" : v >= 100 ? "mod" : "low" });
      }
      const pcv = s.match(/pcv\s*[-:=]?\s*(\d{1,2})\s*%?/i);
      if (pcv) {
        const v = Number(pcv[1]);
        chips.push({ label: `PCV ${v}%`, level: v < 30 ? "high" : v < 36 ? "mod" : "low" });
      }
      const plt = s.match(/platelets?\s*(?:of)?\s*[-:=]?\s*([\d,]+)/i);
      if (plt) {
        const v = Number(plt[1].replace(/,/g, ""));
        chips.push({ label: `Plt ${plt[1]}`, level: v < 100000 ? "high" : v < 150000 ? "mod" : "low" });
      }
      return chips;
    }

    useEffect(() => {
      if (!activeConvId) {
        setMessages([welcomeMsg]);
        setActiveTrace(null);
        return;
      }
      apiJson(`/api/conversations/${encodeURIComponent(activeConvId)}`)
        .then((res) => {
          const loaded = (res.conversation && res.conversation.messages) || [];
          if (loaded.length > 0) {
            setMessages(
              loaded.map((m) => ({
                role: m.role,
                sender: m.sender,
                text: m.text,
                agentTrace: m.agent_trace || [],
              }))
            );
          } else {
            setMessages([welcomeMsg]);
          }
          setActiveTrace(null);
        })
        .catch(() => {
          onConversationChange(null);
        });
    }, [activeConvId]);

    useEffect(() => {
      if (feedRef.current) feedRef.current.scrollTop = feedRef.current.scrollHeight;
    }, [messages, loading]);

    function buildEnrichedQuery(rawText) {
      const parts = [];
      const cleanAge = vitals.age ? String(vitals.age).replace(/\s*(years?|yrs?|yo)\s*$/i, "").trim() : "";
      if (cleanAge || vitals.sex) parts.push([cleanAge && `${cleanAge}yo`, vitals.sex].filter(Boolean).join(" "));
      const vList = [
        vitals.bp && `BP ${vitals.bp}`,
        vitals.hr && `HR ${vitals.hr}`,
        vitals.spo2 && `SpO2 ${vitals.spo2}%`,
        vitals.temp && `T ${vitals.temp}C`,
      ].filter(Boolean);
      if (vList.length) parts.push(vList.join(", "));
      if (vitals.allergies) parts.push(`Allergy/Flag: ${vitals.allergies}`);
      return parts.length ? `[${parts.join(" | ")}]\n${rawText}` : rawText;
    }

    async function sendQuery(customQuery) {
      const base = (customQuery !== undefined ? customQuery : query).trim();
      if (!base || loading) return;
      const fullQuery = customQuery !== undefined ? base : buildEnrichedQuery(base);
      if (customQuery === undefined) setQuery("");

      setMessages((prev) => [...prev, { role: "user", sender: "Clinician", text: fullQuery }]);
      setLoading(true);
      setLiveTraces([]);
      try {
        let res;
        if (window.location.hostname.endsWith(".trycloudflare.com")) {
          const response = await fetch("/api/chat", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
            body: JSON.stringify({ query: fullQuery, conversation_id: activeConvId || "" }),
          });
          const payload = await response.json();
          if (!response.ok) throw new Error(payload.message || `HTTP ${response.status}`);
          res = payload;
        } else {
          const resp = await fetch("/api/chat/stream", {
            method: "POST",
            headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
            body: JSON.stringify({ query: fullQuery, conversation_id: activeConvId || "" }),
          });
          if (!resp.ok || !resp.body) {
            throw new Error(`HTTP ${resp.status}`);
          }
          const reader = resp.body.getReader();
          const decoder = new TextDecoder();
          let buf = "";
          let finalPayload = null;

          while (true) {
            const { value, done } = await reader.read();
            if (done) break;
            buf += decoder.decode(value, { stream: true });
            const frames = buf.split("\n\n");
            buf = frames.pop() || "";
            for (const frame of frames) {
              const evMatch = frame.match(/^event:\s*(\S+)/m);
              const dataMatch = frame.match(/^data:\s*(.+)$/m);
              if (!evMatch || !dataMatch) continue;
              const evType = evMatch[1];
              const payload = JSON.parse(dataMatch[1]);
              if (evType === "agent") {
                setLiveTraces((prev) => [...prev, payload]);
              } else if (evType === "done") {
                finalPayload = payload;
              } else if (evType === "error") {
                throw new Error(payload.message || "Streaming error");
              }
            }
          }
          res = finalPayload || {};
        }

        if (res.conversation_id && res.conversation_id !== activeConvId) {
          onConversationChange(res.conversation_id);
        }
        if (onConversationsUpdated) onConversationsUpdated();
        const newReply = res.reply || "No response.";
        setMessages((prev) => {
          const updated = [
            ...prev,
            {
              role: "assistant",
              sender: "VogueVital Multi-Agent CDSS",
              text: newReply,
              agentTrace: res.agent_trace || [],
            },
          ];
          if (voiceMode) speakText(newReply, updated.length - 1);
          return updated;
        });
      } catch (err) {
        setMessages((prev) => [...prev, { role: "assistant", sender: "Alert", text: `⚠️ ${err.message}` }]);
      } finally {
        setLoading(false);
        setLiveTraces([]);
      }
    }

    function cleanForSpeech(md) {
      return cleanLatexMath(String(md || ""))
        .replace(/^>.*$/gm, "")
        .replace(/[#*_`~]/g, "")
        .replace(/[\u{1F300}-\u{1FAFF}]/gu, "")
        .replace(/\s+/g, " ")
        .trim();
    }

    function stopAllSpeech() {
      if (audioPlayerRef.current) {
        audioPlayerRef.current.pause();
        audioPlayerRef.current = null;
      }
      if (window.speechSynthesis) window.speechSynthesis.cancel();
      setSpeakingIdx(null);
    }

    async function speakText(text, idx) {
      if (speakingIdx === idx) {
        stopAllSpeech();
        return;
      }
      stopAllSpeech();
      const spoken = cleanForSpeech(text).slice(0, 1800);
      if (!spoken) return;
      setSpeakingIdx(idx);

      // 1. Try Neural AI TTS (/api/voice/speak: Groq Orpheus / Edge Neural)
      try {
        const resp = await fetch("/api/voice/speak", {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
          body: JSON.stringify({ text: spoken, voice: "diana" }),
        });
        if (resp.ok) {
          const blob = await resp.blob();
          const url = URL.createObjectURL(blob);
          const audio = new Audio(url);
          audioPlayerRef.current = audio;
          audio.onended = () => {
            URL.revokeObjectURL(url);
            setSpeakingIdx(null);
          };
          audio.onerror = () => {
            URL.revokeObjectURL(url);
            setSpeakingIdx(null);
          };
          await audio.play();
          return;
        }
      } catch {}

      // 2. Fallback: pick clearest non-eSpeak browser voice
      if (!window.speechSynthesis) {
        setSpeakingIdx(null);
        return;
      }
      const utter = new SpeechSynthesisUtterance(spoken);
      const voices = window.speechSynthesis.getVoices() || [];
      const preferred = voices.find((v) =>
        /natural|neural|google|aria|jenny|samantha|libby|sonia/i.test(v.name) && !/espeak|mbrola/i.test(v.name)
      ) || voices.find((v) => /^en/i.test(v.lang) && !/espeak|mbrola/i.test(v.name));
      if (preferred) utter.voice = preferred;
      utter.rate = 0.98;
      utter.pitch = 1.05;
      utter.onend = () => setSpeakingIdx(null);
      utter.onerror = () => setSpeakingIdx(null);
      window.speechSynthesis.speak(utter);
    }

    function handleImageFile(file) {
      if (!file || !file.type.startsWith("image/")) return;
      const reader = new FileReader();
      reader.onload = () => {
        setAttachedImg({ dataUrl: reader.result, name: file.name || "report.png", mime: file.type });
      };
      reader.readAsDataURL(file);
    }

    async function extractImageReport(autoConsult) {
      if (!attachedImg || extractingImg) return;
      setExtractingImg(true);
      try {
        const res = await apiJson("/api/vision/extract", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            image_base64: attachedImg.dataUrl,
            mime_type: attachedImg.mime,
            note: query.trim(),
          }),
        });
        const extracted = res.extracted_text || "";
        const combined = query.trim()
          ? `${query.trim()}\n\n[Extracted Report (${res.model})]\n${extracted}`
          : `[Extracted Investigation Report (${res.model})]\n${extracted}`;
        setAttachedImg(null);
        if (autoConsult) {
          setQuery("");
          await sendQuery(combined);
        } else {
          setQuery(combined);
        }
      } catch (err) {
        setMessages((prev) => [...prev, { role: "assistant", sender: "Vision OCR Alert", text: `⚠️ ${err.message}` }]);
      } finally {
        setExtractingImg(false);
      }
    }

    async function toggleVoiceInput() {
      if (recording && mediaRecRef.current) {
        mediaRecRef.current.stop();
        setRecording(false);
        return;
      }

      if (navigator.mediaDevices && navigator.mediaDevices.getUserMedia && window.MediaRecorder) {
        try {
          const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          const rec = new MediaRecorder(stream);
          audioChunksRef.current = [];
          rec.ondataavailable = (e) => {
            if (e.data && e.data.size > 0) audioChunksRef.current.push(e.data);
          };
          rec.onstop = async () => {
            stream.getTracks().forEach((t) => t.stop());
            const blob = new Blob(audioChunksRef.current, { type: "audio/webm" });
            if (blob.size < 100) return;
            setTranscribing(true);
            try {
              const fd = new FormData();
              fd.append("audio", blob, "voice.webm");
              const resp = await fetch("/api/voice/transcribe", {
                method: "POST",
                headers: { "X-CSRF-Token": csrfToken },
                body: fd,
              });
              const data = await resp.json();
              if (!resp.ok) throw new Error(data.message || "Transcription failed");
              const spoken = (data.text || "").trim();
              if (spoken) {
                if (voiceMode) await sendQuery(spoken);
                else setQuery((q) => (q ? `${q} ${spoken}` : spoken));
              }
            } catch (err) {
              setMessages((prev) => [...prev, { role: "assistant", sender: "Voice Alert", text: `⚠️ ${err.message}` }]);
            } finally {
              setTranscribing(false);
            }
          };
          mediaRecRef.current = rec;
          rec.start();
          setRecording(true);
          return;
        } catch {}
      }

      // Browser Web Speech fallback
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) {
        setMessages((prev) => [...prev, { role: "assistant", sender: "Voice Alert", text: "⚠️ Microphone/Speech API unavailable in this browser." }]);
        return;
      }
      const recog = new SR();
      recog.lang = "en-US";
      setRecording(true);
      recog.onresult = async (ev) => {
        const spoken = ev.results[0][0].transcript;
        setRecording(false);
        if (voiceMode) await sendQuery(spoken);
        else setQuery((q) => (q ? `${q} ${spoken}` : spoken));
      };
      recog.onerror = () => setRecording(false);
      recog.onend = () => setRecording(false);
      recog.start();
    }

    function copyNote(text, idx) {
      if (navigator.clipboard) {
        navigator.clipboard.writeText(text).then(() => {
          setCopiedIdx(idx);
          setTimeout(() => setCopiedIdx(null), 1600);
        });
      }
    }

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <div className="ds-section-heading">
            <span className="ds-section-eyebrow">Point-of-care workspace</span>
            <h2>Clinical Consultation</h2>
            <p className="ds-subtitle">Structured clinical reasoning, grounded in trusted guidance.</p>
          </div>
          <div className="ds-inline-form">
            <button
              className=${`btn-secondary ${voiceMode ? "ds-voice-active" : ""}`}
              onClick=${() => {
                if (voiceMode && window.speechSynthesis) window.speechSynthesis.cancel();
                setVoiceMode((v) => !v);
              }}
            >
              ${voiceMode ? "🔊 Voice On" : "🔇 Voice Mode"}
            </button>
            <button className="btn-secondary" onClick=${() => setShowVitals((v) => !v)}>
              ${showVitals ? "Hide Vitals" : "+ Vitals"}
            </button>
            <button
              className="btn-secondary"
              onClick=${() => {
                onConversationChange(null);
                setMessages([welcomeMsg]);
              }}
            >
              + New Case
            </button>
          </div>
        </div>

        <div className="ds-presets-row">
          ${CLINICAL_PRESETS.map(
            (p) => html`<button key=${p.label} className="ds-chip" onClick=${() => sendQuery(p.query)}>${p.label}</button>`
          )}
        </div>

        ${showVitals &&
        html`
          <div className="ds-card ds-vitals-strip">
            <div className="ds-vitals-grid">
              <input className="ds-input" placeholder="Age" value=${vitals.age} onInput=${(e) => setVitals({ ...vitals, age: e.target.value })} />
              <select className="ds-input" value=${vitals.sex} onChange=${(e) => setVitals({ ...vitals, sex: e.target.value })}>
                <option value="">Sex</option>
                <option value="Male">Male</option>
                <option value="Female">Female</option>
              </select>
              <input className="ds-input" placeholder="BP" value=${vitals.bp} onInput=${(e) => setVitals({ ...vitals, bp: e.target.value })} />
              <input className="ds-input" placeholder="HR" value=${vitals.hr} onInput=${(e) => setVitals({ ...vitals, hr: e.target.value })} />
              <input className="ds-input" placeholder="SpO2 %" value=${vitals.spo2} onInput=${(e) => setVitals({ ...vitals, spo2: e.target.value })} />
              <input className="ds-input" placeholder="Temp C" value=${vitals.temp} onInput=${(e) => setVitals({ ...vitals, temp: e.target.value })} />
              <input className="ds-input" placeholder="Allergies" value=${vitals.allergies} onInput=${(e) => setVitals({ ...vitals, allergies: e.target.value })} />
            </div>
          </div>
        `}

        <div className="chat-feed" ref=${feedRef} role="log" aria-live="polite" aria-label="Clinical consultation feed">
          ${messages.length === 1 &&
          !activeConvId &&
          html`
            <div className="vv-hero-card">
              <div className="vv-hero-badge">6-Agent Clinical Board • FastMCP</div>
              <h3 className="vv-hero-title">Ready for point-of-care clinical reasoning</h3>
              <p className="ds-subtitle">
                Grounded in <strong>🇳🇬 NSTG 2022</strong> & <strong>🌐 EPFL Global</strong>. Type a case, upload a lab report, or speak hands-free.
              </p>
              <div className="vv-hero-actions">
                <button className="btn-secondary" onClick=${() => fileInputRef.current && fileInputRef.current.click()}>
                  📎 Scan Lab / Report Image
                </button>
                <button className="btn-secondary" onClick=${toggleVoiceInput}>
                  🎙️ Start Voice Consult
                </button>
              </div>
            </div>
          `}
          ${messages.map(
            (m, i) => html`
              <div key=${i} className=${`chat-message ${m.role}`}>
                <div className="ds-msg-top">
                  <div className="msg-sender">${m.sender}</div>
                  ${m.role === "assistant" &&
                  html`
                    <div className="ds-inline-form">
                      <button className="ds-copy-btn" onClick=${() => window.print()}>
                        🖨️ Print / PDF
                      </button>
                      <button className="ds-copy-btn" onClick=${() => speakText(m.text, i)}>
                        ${speakingIdx === i ? "⏹ Stop" : "🔊 Read"}
                      </button>
                      <button className="ds-copy-btn" onClick=${() => copyNote(m.text, i)}>
                        ${copiedIdx === i ? "✓ Copied" : "Copy"}
                      </button>
                    </div>
                  `}
                </div>
                ${m.role === "assistant" &&
                Array.isArray(m.agentTrace) &&
                m.agentTrace.length > 0 &&
                html`
                  <div className="ds-agent-trace-wrap">
                    <div className="ds-agent-trace">
                      ${m.agentTrace.map(
                        (t, idx) => html`
                          <button
                            key=${idx}
                            className=${`ds-agent-pill ${activeTrace && activeTrace.msgIdx === i && activeTrace.agentIdx === idx ? "active" : ""}`}
                            title=${t.summary || ""}
                            onClick=${() =>
                              setActiveTrace(
                                activeTrace && activeTrace.msgIdx === i && activeTrace.agentIdx === idx
                                  ? null
                                  : { msgIdx: i, agentIdx: idx, trace: t }
                              )
                            }
                          >
                            ✓ ${t.agent} (${t.duration_ms}ms)
                          </button>
                        `
                      )}
                    </div>
                    ${activeTrace &&
                    activeTrace.msgIdx === i &&
                    html`
                      <div className="cdss-card cdss-purple" style=${{ marginBottom: "12px" }}>
                        <div className="cdss-card-title">
                          ${activeTrace.trace.agent} — ${activeTrace.trace.role || activeTrace.trace.mode}
                        </div>
                        <div className="ds-subtitle" style=${{ marginBottom: "6px" }}>
                          Mode: <code>${activeTrace.trace.mode}</code> • Latency: ${activeTrace.trace.duration_ms}ms
                          ${activeTrace.trace.tools_used && activeTrace.trace.tools_used.length > 0
                            ? ` • Tools: ${activeTrace.trace.tools_used.join(", ")}`
                            : ""}
                        </div>
                        <div
                          className="markdown-body"
                          dangerouslySetInnerHTML=${renderMarkdown(activeTrace.trace.report || activeTrace.trace.summary || "")}
                        ></div>
                      </div>
                    `}
                  </div>
                `}
                ${m.role === "user" &&
                (() => {
                  const chips = extractClinicalChips(m.text);
                  if (!chips.length) return null;
                  return html`
                    <div className="ds-vital-chips">
                      ${chips.map(
                        (ch, ci) => html`<span key=${ci} className=${`ds-vital-chip risk-${ch.level}`}>${ch.label}</span>`
                      )}
                    </div>
                  `;
                })()}
                ${m.role === "assistant"
                  ? html`<${ClinicalMessageBody} text=${m.text} />`
                  : html`<div className="markdown-body" dangerouslySetInnerHTML=${renderMarkdown(m.text)}></div>`}
              </div>
            `
          )}
          ${loading &&
          html`
            <div className="chat-message assistant">
              <div className="msg-sender">VogueVital Multi-Agent Board (Live)</div>
              ${liveTraces.length > 0 &&
              html`
                <div className="ds-agent-trace">
                  ${liveTraces.map(
                    (t, idx) => html`<span key=${idx} className="ds-agent-pill">✓ ${t.agent} (${t.duration_ms}ms)</span>`
                  )}
                </div>
              `}
              <div className="ds-loading">
                ${liveTraces.length === 0
                  ? "Dispatching 6-agent clinical board..."
                  : `Running remaining specialists (${liveTraces.length}/6 complete)...`}
              </div>
            </div>
          `}
        </div>

        ${attachedImg &&
        html`
          <div className="ds-card ds-img-preview">
            <img src=${attachedImg.dataUrl} alt="Report" className="ds-img-thumb" />
            <div className="ds-stack-sm" style=${{ flex: 1 }}>
              <strong>${attachedImg.name}</strong>
              <div className="ds-inline-form">
                <button className="btn-primary" disabled=${extractingImg} onClick=${() => extractImageReport(true)}>
                  ${extractingImg ? "Extracting..." : "Extract & Consult →"}
                </button>
                <button className="btn-secondary" disabled=${extractingImg} onClick=${() => extractImageReport(false)}>
                  Extract to Box
                </button>
                <button className="btn-secondary" onClick=${() => setAttachedImg(null)}>✕</button>
              </div>
            </div>
          </div>
        `}

        <div className="ds-composer">
          <input
            ref=${fileInputRef}
            type="file"
            accept="image/*"
            style=${{ display: "none" }}
            onChange=${(e) => {
              if (e.target.files && e.target.files[0]) handleImageFile(e.target.files[0]);
              e.target.value = "";
            }}
          />
          <button
            className="btn-secondary ds-touch-btn"
            aria-label="Upload lab or investigation report image"
            title="Upload lab or investigation report image"
            onClick=${() => fileInputRef.current && fileInputRef.current.click()}
          >
            📎 <span className="hide-xs">Report</span>
          </button>
          <button
            className=${`btn-secondary ds-touch-btn ${recording ? "ds-mic-recording" : ""}`}
            aria-label=${recording ? "Stop voice recording" : "Speak clinical presentation"}
            title="Speak clinical presentation (Whisper / Web Speech)"
            disabled=${transcribing}
            onClick=${toggleVoiceInput}
          >
            ${recording ? "⏹ Stop" : transcribing ? "..." : "🎙️"}
          </button>
          <textarea
            className="ds-textarea"
            rows="2"
            placeholder="Case presentation, paste report image, or press 🎙️ to speak... (Ctrl+Enter)"
            value=${query}
            onInput=${(e) => setQuery(e.target.value)}
            onPaste=${(e) => {
              const items = e.clipboardData && e.clipboardData.items;
              if (!items) return;
              for (const item of items) {
                if (item.type && item.type.startsWith("image/")) {
                  handleImageFile(item.getAsFile());
                  break;
                }
              }
            }}
            onKeyDown=${(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === "Enter") sendQuery();
            }}
          ></textarea>
          <button className="btn-primary ds-send-btn" disabled=${loading} onClick=${() => sendQuery()}>
            ${loading ? "..." : "Consult →"}
          </button>
        </div>
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 2. Medical Q&A
  // ---------------------------------------------------------------------------
  function MedicalQaView() {
    const [question, setQuestion] = useState("");
    const [context, setContext] = useState("");
    const [answer, setAnswer] = useState("");
    const [illustrations, setIllustrations] = useState([]);
    const [zoomImg, setZoomImg] = useState(null);
    const [loading, setLoading] = useState(false);

    async function askQuestion(customQ) {
      const q = (customQ !== undefined ? customQ : question).trim();
      if (!q || loading) return;
      if (customQ !== undefined) setQuestion(q);
      setLoading(true);
      setIllustrations([]);
      try {
        const res = await apiJson("/api/qa", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ question: q, context }),
        });
        setAnswer(res.answer || "No answer.");
        setIllustrations(res.illustrations || []);
      } catch (err) {
        setAnswer(`⚠️ ${err.message}`);
      } finally {
        setLoading(false);
      }
    }

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Medical Q&A</h2>
        </div>

        <div className="qa-layout">
          <div className="ds-card ds-stack-sm">
            <div className="ds-presets-col">
              ${QA_PRESETS.map(
                (q) => html`<button key=${q} className="ds-preset-btn" onClick=${() => askQuestion(q)}>${q}</button>`
              )}
            </div>
            <textarea
              className="ds-textarea"
              rows="3"
              placeholder="Ask a clinical or pharmacology question..."
              value=${question}
              onInput=${(e) => setQuestion(e.target.value)}
            ></textarea>
            <input
              className="ds-input"
              type="text"
              placeholder="Context (optional): e.g. Pregnancy, eGFR 35"
              value=${context}
              onInput=${(e) => setContext(e.target.value)}
            />
            <button className="btn-primary ds-full-btn" disabled=${loading} onClick=${() => askQuestion()}>
              ${loading ? "Synthesizing..." : "Ask →"}
            </button>
          </div>

          <div className="qa-response-box">
            ${answer
              ? html`
                  <div className="ds-msg-top" style=${{ marginBottom: "12px" }}>
                    <div className="msg-sender">Evidence-Grounded Answer</div>
                    <button
                      className="ds-copy-btn"
                      onClick=${() => navigator.clipboard && navigator.clipboard.writeText(answer)}
                    >
                      Copy
                    </button>
                  </div>
                  <${ClinicalMessageBody} text=${answer} />
                  ${illustrations.length > 0 &&
                  html`
                    <div className="ds-illu-section">
                      <div className="ds-kpi-label" style=${{ marginBottom: "10px" }}>Visual Clinical Illustrations</div>
                      <div className="ds-illu-grid">
                        ${illustrations.map(
                          (img, idx) => html`
                            <div key=${idx} className="ds-illu-card" onClick=${() => setZoomImg(img)}>
                              <img src=${img.url} alt=${img.title} className="ds-illu-img" loading="lazy" />
                              <div className="ds-illu-meta">
                                <div className="ds-kb-title">${img.title}</div>
                                ${img.caption && html`<div className="ds-kb-auth">${img.caption}</div>`}
                              </div>
                            </div>
                          `
                        )}
                      </div>
                    </div>
                  `}
                `
              : html`<div className="ds-empty">Select a topic or ask a question.</div>`}
          </div>
        </div>

        ${zoomImg &&
        html`
          <div className="ds-modal-backdrop" onClick=${() => setZoomImg(null)}>
            <div className="ds-modal ds-illu-modal" onClick=${(e) => e.stopPropagation()}>
              <div className="ds-section-header">
                <h3>${zoomImg.title}</h3>
                <button className="btn-secondary" onClick=${() => setZoomImg(null)}>✕</button>
              </div>
              <img src=${zoomImg.full_url || zoomImg.url} alt=${zoomImg.title} className="ds-illu-zoom-img" />
              ${zoomImg.caption && html`<div className="ds-subtitle">${zoomImg.caption}</div>`}
              <div className="ds-mono-sm">Source: ${zoomImg.source}</div>
            </div>
          </div>
        `}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 3. Knowledge Base
  // ---------------------------------------------------------------------------
  function KnowledgeBaseView({ user }) {
    const [summary, setSummary] = useState(null);
    const [dataset, setDataset] = useState("all");
    const [search, setSearch] = useState("");
    const [debouncedSearch, setDebouncedSearch] = useState("");
    const [catalog, setCatalog] = useState([]);
    const [totalMatches, setTotalMatches] = useState(0);
    const [offset, setOffset] = useState(0);
    const [selectedDoc, setSelectedDoc] = useState(null);
    const [loadingDoc, setLoadingDoc] = useState(false);
    const [editorGuideline, setEditorGuideline] = useState(null);
    const [editorIsNew, setEditorIsNew] = useState(false);
    const [refreshVersion, setRefreshVersion] = useState(0);
    const [kbMessage, setKbMessage] = useState("");
    const limit = 40;
    const isAdmin = Boolean(user && user.is_admin);

    useEffect(() => {
      const t = setTimeout(() => {
        setDebouncedSearch(search);
        setOffset(0);
      }, 250);
      return () => clearTimeout(t);
    }, [search]);

    useEffect(() => {
      apiJson("/api/resources/read?uri=guidelines://summary")
        .then((res) => setSummary(res.content))
        .catch((err) => setKbMessage(`Could not load guideline summary: ${err.message}`));
    }, [refreshVersion]);

    useEffect(() => {
      const params = new URLSearchParams({
        uri: "guidelines://catalog",
        limit: String(limit),
        offset: String(offset),
      });
      if (dataset !== "all") params.set("dataset", dataset);
      if (debouncedSearch) params.set("search", debouncedSearch);

      apiJson(`/api/resources/read?${params.toString()}`)
        .then((res) => {
          setCatalog(res.content.catalog || []);
          setTotalMatches(res.content.total_conditions || 0);
        })
        .catch((err) => setKbMessage(`Could not load guideline catalog: ${err.message}`));
    }, [dataset, debouncedSearch, offset, refreshVersion]);

    async function openGuideline(recordId) {
      setLoadingDoc(true);
      try {
        const res = await apiJson(`/api/guidelines/${encodeURIComponent(recordId)}`);
        setSelectedDoc(res.guideline);
      } catch (err) {
        setSelectedDoc({ error: err.message });
      } finally {
        setLoadingDoc(false);
      }
    }

    async function saveGuideline(payload) {
      const creating = editorIsNew;
      const url = creating
        ? "/api/admin/guidelines"
        : `/api/admin/guidelines/${encodeURIComponent(editorGuideline.id)}`;
      const body = creating
        ? { dataset: payload.dataset, guideline: payload.guideline }
        : payload.guideline;
      const result = await apiJson(url, {
        method: creating ? "POST" : "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      setSelectedDoc(result.guideline);
      setEditorGuideline(null);
      setKbMessage(creating ? "Guideline added." : "Guideline updated.");
      setRefreshVersion((version) => version + 1);
    }

    async function deleteGuideline() {
      if (!selectedDoc || !selectedDoc.id) return;
      if (!window.confirm(
        `Remove "${selectedDoc.condition}" from the active guideline library? Original dataset files remain unchanged.`
      )) return;
      try {
        await apiJson(`/api/admin/guidelines/${encodeURIComponent(selectedDoc.id)}`, {
          method: "DELETE",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ confirm: true }),
        });
        setSelectedDoc(null);
        setKbMessage("Guideline removed from the active library.");
        setRefreshVersion((version) => version + 1);
      } catch (err) {
        setKbMessage(`Could not remove guideline: ${err.message}`);
      }
    }

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Guidelines</h2>
          ${isAdmin && html`
            <button
              className="btn-primary"
              onClick=${() => {
                setKbMessage("");
                setEditorIsNew(true);
                setEditorGuideline({
                  dataset_id: dataset === "epfl" ? "epfl" : "nstg",
                  record: { title: "", source: "", source_url: "", full_text: "" },
                });
              }}
            >＋ Add guideline</button>
          `}
          <input
            className="ds-input"
            style=${{ maxWidth: "320px" }}
            type="text"
            placeholder="Search condition or source..."
            value=${search}
            onInput=${(e) => setSearch(e.target.value)}
          />
        </div>

        ${summary &&
        html`
          <div className="ds-kpi-grid">
            <${MetricCard} label="Total" value=${summary.total_clinical_guidelines.toLocaleString()} accent="#0284c7" />
            <${MetricCard} label="🇳🇬 NSTG 2022" value=${summary.nigerian_standard_treatment_guidelines_count.toLocaleString()} accent="#10b981" />
            <${MetricCard} label="🌐 EPFL Global" value=${summary.epfl_global_guidelines_count.toLocaleString()} accent="#8b5cf6" />
          </div>
        `}

        ${kbMessage && html`<div className="ds-subtitle" role="status">${kbMessage}</div>`}

        <div className="ds-filter-pills">
          ${[
            ["all", "All"],
            ["nstg", "🇳🇬 NSTG"],
            ["epfl", "🌐 EPFL"],
          ].map(
            ([id, label]) => html`
              <button
                key=${id}
                className=${`ds-pill ${dataset === id ? "active" : ""}`}
                onClick=${() => {
                  setDataset(id);
                  setOffset(0);
                }}
              >
                ${label}
              </button>
            `
          )}
        </div>

        <div className="ds-kb-grid">
          <div className="ds-card ds-kb-list">
            <div className="ds-kb-list-head">
              <span>${catalog.length} / ${totalMatches.toLocaleString()}</span>
              <div className="ds-pagination">
                <button className="btn-secondary" disabled=${offset === 0} onClick=${() => setOffset(Math.max(0, offset - limit))}>←</button>
                <button className="btn-secondary" disabled=${offset + limit >= totalMatches} onClick=${() => setOffset(offset + limit)}>→</button>
              </div>
            </div>
            <div className="ds-kb-items">
              ${catalog.map(
                (item) => html`
                  <button
                    key=${item.id || item.uri + item.condition}
                    className=${`ds-kb-item ${selectedDoc && selectedDoc.id === item.id ? "active" : ""}`}
                    onClick=${() => openGuideline(item.id)}
                  >
                    <span className=${item.dataset === "nstg" ? "badge-nstg" : "badge-epfl"}>
                      ${item.dataset === "nstg" ? "NSTG" : "EPFL"}
                    </span>
                    <div className="ds-kb-item-text">
                      <div className="ds-kb-title">${item.condition}</div>
                      <div className="ds-kb-auth">${item.issuing_authority}</div>
                    </div>
                  </button>
                `
              )}
            </div>
          </div>

          <div className="ds-card ds-kb-reader">
            ${loadingDoc
              ? html`<div className="ds-loading">Loading...</div>`
              : selectedDoc
              ? selectedDoc.error
                ? html`<div className="ds-empty">⚠️ ${selectedDoc.error}</div>`
                : html`
                    <div>
                      <div className="ds-msg-top">
                        <div className="ds-reader-meta">
                          <span className=${selectedDoc.dataset && selectedDoc.dataset.includes("NSTG") ? "badge-nstg" : "badge-epfl"}>
                            ${selectedDoc.dataset}
                          </span>
                          <span className="ds-subtitle">${selectedDoc.jurisdiction}</span>
                        </div>
                        <button
                          className="ds-copy-btn"
                          onClick=${() => navigator.clipboard && navigator.clipboard.writeText(selectedDoc.full_text || "")}
                        >
                          Copy
                        </button>
                        ${isAdmin && html`
                          <button
                            className="btn-secondary"
                            onClick=${() => {
                              setKbMessage("");
                              setEditorIsNew(false);
                              setEditorGuideline(selectedDoc);
                            }}
                          >Edit</button>
                          <button className="btn-secondary" onClick=${deleteGuideline}>Remove</button>
                        `}
                      </div>
                      <h3 style=${{ margin: "12px 0 16px" }}>${selectedDoc.condition}</h3>
                      <${ClinicalMessageBody} text=${selectedDoc.full_text || ""} />
                    </div>
                  `
              : html`<div className="ds-empty">Select a guideline to read.</div>`}
          </div>
        </div>
        ${editorGuideline && html`
          <${GuidelineEditorModal}
            guideline=${editorGuideline}
            isNew=${editorIsNew}
            onClose=${() => setEditorGuideline(null)}
            onSave=${saveGuideline}
          />
        `}
      </div>
    `;
  }

  function GuidelineEditorModal({ guideline, isNew, onClose, onSave }) {
    const initial = guideline.record || {};
    const [dataset, setDataset] = useState(guideline.dataset_id || "nstg");
    const [title, setTitle] = useState(initial.title || guideline.condition || "");
    const [source, setSource] = useState(initial.source || guideline.issuing_authority || "");
    const [sourceUrl, setSourceUrl] = useState(initial.source_url || "");
    const [fullText, setFullText] = useState(initial.full_text || guideline.full_text || "");
    const [saving, setSaving] = useState(false);
    const [error, setError] = useState("");

    async function submit(event) {
      event.preventDefault();
      setSaving(true);
      setError("");
      try {
        await onSave({
          dataset,
          guideline: { title, source, source_url: sourceUrl, full_text: fullText },
        });
      } catch (err) {
        setError(err.message);
      } finally {
        setSaving(false);
      }
    }

    return html`
      <div className="ds-modal-backdrop" onClick=${onClose}>
        <form
          className="ds-modal ds-stack-sm vv-guideline-editor"
          role="dialog"
          aria-modal="true"
          aria-labelledby="guideline-editor-title"
          onClick=${(event) => event.stopPropagation()}
          onSubmit=${submit}
        >
          <h2 id="guideline-editor-title">${isNew ? "Add guideline" : "Edit guideline"}</h2>
          ${isNew && html`
            <label>
              Dataset
              <select className="ds-input" value=${dataset} onChange=${(event) => setDataset(event.target.value)}>
                <option value="nstg">NSTG 2022</option>
                <option value="epfl">EPFL Global</option>
              </select>
            </label>
          `}
          <label>
            Title
            <input className="ds-input" required maxlength="300" value=${title} onInput=${(event) => setTitle(event.target.value)} />
          </label>
          <label>
            Source / issuing authority
            <input className="ds-input" maxlength="300" value=${source} onInput=${(event) => setSource(event.target.value)} />
          </label>
          <label>
            Source URL
            <input className="ds-input" type="url" maxlength="2048" value=${sourceUrl} onInput=${(event) => setSourceUrl(event.target.value)} />
          </label>
          <label>
            Guideline text
            <textarea className="ds-textarea" required rows="12" maxlength="1000000" value=${fullText} onInput=${(event) => setFullText(event.target.value)}></textarea>
          </label>
          ${error && html`<div className="ds-error" role="alert">${error}</div>`}
          <div className="ds-inline-form">
            <button type="button" className="btn-secondary" onClick=${onClose}>Cancel</button>
            <button type="submit" className="btn-primary" disabled=${saving}>
              ${saving ? "Saving…" : "Save guideline"}
            </button>
          </div>
        </form>
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 4. Medical News & AI
  // ---------------------------------------------------------------------------
  function MedicalNewsView() {
    const [category, setCategory] = useState("all");
    const [topic, setTopic] = useState("");
    const [articles, setArticles] = useState([]);
    const [loading, setLoading] = useState(false);

    const loadNews = useCallback(async (cat, customTopic) => {
      setLoading(true);
      try {
        const res = await apiJson("/api/news", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ category: cat, topic: customTopic || "" }),
        });
        setArticles(res.articles || []);
      } catch {
        setArticles([]);
      } finally {
        setLoading(false);
      }
    }, []);

    useEffect(() => {
      loadNews("all", "");
    }, [loadNews]);

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Medical News & AI</h2>
          <div className="ds-inline-form">
            <input
              className="ds-input"
              type="text"
              placeholder="Topic (e.g. GLP-1)..."
              value=${topic}
              onInput=${(e) => setTopic(e.target.value)}
            />
            <button className="btn-primary" onClick=${() => loadNews(category, topic)}>Go</button>
          </div>
        </div>

        <div className="ds-filter-pills">
          ${[
            ["all", "All"],
            ["ai", "AI"],
            ["clinical", "Clinical"],
            ["pharma", "Pharma"],
            ["global", "Global"],
          ].map(
            ([id, label]) => html`
              <button
                key=${id}
                className=${`ds-pill ${category === id ? "active" : ""}`}
                onClick=${() => {
                  setCategory(id);
                  loadNews(id, topic);
                }}
              >
                ${label}
              </button>
            `
          )}
        </div>

        ${loading
          ? html`<div className="ds-loading">Loading briefings...</div>`
          : html`
              <div className="news-grid">
                ${articles.map(
                  (a, idx) => html`
                    <article key=${idx} className="news-card ds-stack-sm">
                      <div className="news-card-meta">
                        <span className="ds-pill active">${a.category || "Clinical"}</span>
                        <span className="ds-subtitle">
                          ${a.is_live ? "🔴 LIVE • " : ""}${a.source || "VogueVital"}${a.date ? ` • ${a.date}` : ""}
                        </span>
                      </div>
                      <h3>${a.title || a.headline}</h3>
                      <p>${a.summary}</p>
                      ${a.guideline_impact &&
                      html`<div className="cdss-card cdss-green"><div className="cdss-card-title">Guideline Impact</div><div className="ds-subtitle">${a.guideline_impact}</div></div>`}
                      ${a.url &&
                      html`<a className="ds-copy-btn" href=${a.url} target="_blank" rel="noopener noreferrer" style=${{ alignSelf: "flex-start", textDecoration: "none" }}>Read source ↗</a>`}
                    </article>
                  `
                )}
              </div>
            `}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 5. Calculators & Safety
  // ---------------------------------------------------------------------------
  function ClinicalResultCard({ toolResult }) {
    if (!toolResult) return null;
    if (toolResult.error) return html`<div className="ds-card ds-risk-card risk-high">⚠️ ${toolResult.error}</div>`;
    const r = toolResult.result || {};
    const risk = (r.risk_level || r.risk_category || r.severity || "").toLowerCase();
    const riskClass = risk.includes("high") || risk.includes("major") || risk.includes("contraindicated")
      ? "risk-high"
      : risk.includes("moderate") || risk.includes("intermediate")
      ? "risk-mod"
      : "risk-low";

    return html`
      <div className=${`ds-card ds-risk-card ${riskClass}`}>
        <div className="ds-risk-header">
          <div>
            <div className="ds-kpi-label">${toolResult.tool.replace(/_/g, " ")}</div>
            <div className="ds-risk-title">
              ${r.score !== undefined ? `Score: ${r.score}` : r.status || "Done"}
              ${r.risk_level || r.risk_category ? ` • ${r.risk_level || r.risk_category}` : ""}
            </div>
          </div>
          ${(r.risk_level || r.risk_category) &&
          html`<span className=${`ds-risk-badge ${riskClass}`}>${r.risk_level || r.risk_category}</span>`}
        </div>
        ${(r.clinical_recommendation || r.recommendation || r.summary) &&
        html`<div className="ds-impact-box">${r.clinical_recommendation || r.recommendation || r.summary}</div>`}
        ${Array.isArray(r.interactions) &&
        r.interactions.length > 0 &&
        html`
          <div className="ds-interactions-list">
            ${r.interactions.map(
              (ix, idx) => html`
                <div key=${idx} className="ds-probe-row">
                  <div className="ds-probe-head">
                    <strong>${(ix.pair || []).join(" + ") || ix.drugs || "Interaction"}</strong>
                    <span className="ds-score-pill">${ix.severity || "Alert"}</span>
                  </div>
                  <div className="ds-probe-excerpt">${ix.mechanism || ix.clinical_effect || ix.management}</div>
                </div>
              `
            )}
          </div>
        `}
      </div>
    `;
  }

  function CalculatorsView() {
    const [toolResult, setToolResult] = useState(null);
    const [drugs, setDrugs] = useState("Warfarin, Aspirin, Lisinopril");
    const [contraDrug, setContraDrug] = useState("Lisinopril");
    const [contraCond, setContraCond] = useState("Pregnancy");
    const [heart, setHeart] = useState({ history: 2, ekg: 1, age: 1, risk_factors: 2, troponin: 1 });
    const [chads, setChads] = useState({
      age: 72, sex: "male", chf: false, hypertension: true, diabetes: true, stroke: false, vascular_disease: false,
    });
    const [wells, setWells] = useState({
      clinical_signs_dvt: true, pe_most_likely: true, heart_rate: 108,
      immobilization_or_surgery: false, prior_dvt_or_pe: false, hemoptysis: false, active_malignancy: false,
    });
    const [remoteCatalog, setRemoteCatalog] = useState(null);
    const [remoteToolKey, setRemoteToolKey] = useState("");
    const [remoteArguments, setRemoteArguments] = useState("{}");
    const [remoteResult, setRemoteResult] = useState(null);
    const [remoteMessage, setRemoteMessage] = useState("");
    const [remoteLoading, setRemoteLoading] = useState(false);
    const [confirmNoPhi, setConfirmNoPhi] = useState(false);
    const [researchQuery, setResearchQuery] = useState("");
    const [researchResult, setResearchResult] = useState(null);
    const [researchMessage, setResearchMessage] = useState("");
    const [researchLoading, setResearchLoading] = useState(false);
    const [researchConfirmNoPhi, setResearchConfirmNoPhi] = useState(false);

    async function runTool(tool, argumentsObj) {
      try {
        const res = await apiJson("/api/tools/call", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ tool, arguments: argumentsObj }),
        });
        setToolResult({ tool, result: res.result });
      } catch (err) {
        setToolResult({ tool, error: err.message });
      }
    }

    async function discoverRemoteTools() {
      setRemoteLoading(true);
      setRemoteMessage("");
      try {
        const catalog = await apiJson("/api/external-mcp/tools");
        setRemoteCatalog(catalog);
        const firstTool = catalog.tools && catalog.tools[0];
        if (firstTool) {
          setRemoteToolKey(`${firstTool.server_id}/${firstTool.name}`);
        }
      } catch (error) {
        setRemoteMessage(`Could not connect to external MCP servers: ${error.message}`);
      } finally {
        setRemoteLoading(false);
      }
    }

    async function callRemoteTool() {
      const selectedTool = (remoteCatalog?.tools || []).find(
        (tool) => `${tool.server_id}/${tool.name}` === remoteToolKey
      );
      if (!selectedTool) return;
      let argumentsObj;
      try {
        argumentsObj = JSON.parse(remoteArguments);
        if (!argumentsObj || Array.isArray(argumentsObj) || typeof argumentsObj !== "object") {
          throw new Error("Arguments must be a JSON object.");
        }
      } catch (error) {
        setRemoteMessage(`Invalid tool arguments: ${error.message}`);
        return;
      }
      setRemoteLoading(true);
      setRemoteMessage("");
      setRemoteResult(null);
      try {
        const result = await apiJson("/api/external-mcp/call", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            server_id: selectedTool.server_id,
            tool: selectedTool.name,
            arguments: argumentsObj,
            confirm_no_phi: confirmNoPhi,
          }),
        });
        setRemoteResult(result);
      } catch (error) {
        setRemoteMessage(`External MCP call failed: ${error.message}`);
      } finally {
        setRemoteLoading(false);
        setConfirmNoPhi(false);
      }
    }

    async function runMCPResearch() {
      if (!researchQuery.trim()) {
        setResearchMessage("Enter a general research topic first.");
        return;
      }
      setResearchLoading(true);
      setResearchMessage("");
      setResearchResult(null);
      try {
        const result = await apiJson("/api/mcp/research", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            query: researchQuery.trim(),
            confirm_no_phi: researchConfirmNoPhi,
          }),
        });
        setResearchResult(result);
      } catch (error) {
        setResearchMessage(`MCP research failed: ${error.message}`);
      } finally {
        setResearchLoading(false);
        setResearchConfirmNoPhi(false);
      }
    }

    const selectedRemoteTool = (remoteCatalog?.tools || []).find(
      (tool) => `${tool.server_id}/${tool.name}` === remoteToolKey
    );

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Calculators & Safety</h2>
        </div>

        <${ClinicalResultCard} toolResult=${toolResult} />

        <div className="ds-calc-grid">
          <div className="ds-card ds-stack-sm">
            <h3>HEART Score</h3>
            <div className="ds-form-grid">
              ${["history", "ekg", "age", "risk_factors", "troponin"].map(
                (field) => html`
                  <label key=${field} className="ds-field">
                    <span>${field.replace("_", " ")} (0-2)</span>
                    <input
                      className="ds-input"
                      type="number"
                      min="0"
                      max="2"
                      value=${heart[field]}
                      onInput=${(e) => setHeart({ ...heart, [field]: Number(e.target.value) })}
                    />
                  </label>
                `
              )}
            </div>
            <button className="btn-primary ds-full-btn" onClick=${() => runTool("calculate_heart_score", heart)}>Calculate</button>
          </div>

          <div className="ds-card ds-stack-sm">
            <h3>CHA₂DS₂-VASc</h3>
            <div className="ds-form-grid">
              <label className="ds-field">
                <span>Age</span>
                <input className="ds-input" type="number" value=${chads.age} onInput=${(e) => setChads({ ...chads, age: Number(e.target.value) })} />
              </label>
              <label className="ds-field">
                <span>Sex</span>
                <select className="ds-input" value=${chads.sex} onChange=${(e) => setChads({ ...chads, sex: e.target.value })}>
                  <option value="male">Male</option>
                  <option value="female">Female</option>
                </select>
              </label>
            </div>
            <div className="ds-checks">
              ${["chf", "hypertension", "diabetes", "stroke", "vascular_disease"].map(
                (k) => html`
                  <label key=${k} className="ds-check">
                    <input type="checkbox" checked=${chads[k]} onChange=${(e) => setChads({ ...chads, [k]: e.target.checked })} />
                    <span>${k.replace("_", " ")}</span>
                  </label>
                `
              )}
            </div>
            <button className="btn-primary ds-full-btn" onClick=${() => runTool("calculate_cha2ds2_vasc", chads)}>Calculate</button>
          </div>

          <div className="ds-card ds-stack-sm">
            <h3>Wells PE</h3>
            <label className="ds-field">
              <span>Heart Rate (bpm)</span>
              <input className="ds-input" type="number" value=${wells.heart_rate} onInput=${(e) => setWells({ ...wells, heart_rate: Number(e.target.value) })} />
            </label>
            <div className="ds-checks">
              ${[
                ["clinical_signs_dvt", "DVT Signs"],
                ["pe_most_likely", "PE Likely"],
                ["immobilization_or_surgery", "Immob/Surg"],
                ["prior_dvt_or_pe", "Prior VTE"],
                ["hemoptysis", "Hemoptysis"],
                ["active_malignancy", "Cancer"],
              ].map(
                ([k, label]) => html`
                  <label key=${k} className="ds-check">
                    <input type="checkbox" checked=${wells[k]} onChange=${(e) => setWells({ ...wells, [k]: e.target.checked })} />
                    <span>${label}</span>
                  </label>
                `
              )}
            </div>
            <button className="btn-primary ds-full-btn" onClick=${() => runTool("calculate_wells_pe_score", wells)}>Calculate</button>
          </div>

          <div className="ds-card ds-stack-sm">
            <h3>Medication Safety</h3>
            <input className="ds-input" placeholder="Drugs (comma-separated)" value=${drugs} onInput=${(e) => setDrugs(e.target.value)} />
            <button
              className="btn-primary ds-full-btn"
              onClick=${() =>
                runTool("check_drug_interactions", {
                  drugs: drugs.split(",").map((s) => s.trim()).filter(Boolean),
                })
              }
            >
              Screen Interactions
            </button>
            <div className="ds-form-grid">
              <input className="ds-input" placeholder="Drug" value=${contraDrug} onInput=${(e) => setContraDrug(e.target.value)} />
              <input className="ds-input" placeholder="Condition" value=${contraCond} onInput=${(e) => setContraCond(e.target.value)} />
            </div>
            <button
              className="btn-secondary ds-full-btn"
              onClick=${() => runTool("check_contraindications", { medication: contraDrug, condition: contraCond })}
            >
              Check Contraindication
            </button>
          </div>
        </div>

        <div className="ds-card ds-stack-sm">
          <h3>MCP Research Agent</h3>
          <p className="ds-subtitle">
            VogueVital discovers tools from its in-app FastMCP server, lets the configured model select
            relevant sources, executes them through MCP, then synthesizes the results. No separate MCP
            process or cloud deployment is needed.
          </p>
          <p className="ds-subtitle">
            Available sources include VogueVital NSTG/EPFL guidelines, Europe PMC literature,
            ClinicalTrials.gov, NLM RxNorm, FDA drug labels and aggregate FAERS signals, plus configured
            remote MCPs such as Tavily. Public source/API use is free at standard limits; your configured
            language-model provider may charge for inference.
          </p>
          <label className="ds-field">
            General research topic (never enter a patient case)
            <textarea
              className="ds-textarea"
              rows="3"
              maxlength="500"
              placeholder="e.g., Current evidence for inhaled corticosteroids in adult asthma"
              value=${researchQuery}
              onInput=${(event) => {
                setResearchQuery(event.target.value);
                setResearchConfirmNoPhi(false);
              }}
            ></textarea>
          </label>
          <label className="ds-check">
            <input
              type="checkbox"
              checked=${researchConfirmNoPhi}
              onChange=${(event) => setResearchConfirmNoPhi(event.target.checked)}
            />
            <span>
              I confirm this is a general, non-identifying research query; it contains no patient details.
            </span>
          </label>
          <button
            className="btn-primary ds-full-btn"
            disabled=${researchLoading || !researchConfirmNoPhi || !researchQuery.trim()}
            onClick=${runMCPResearch}
          >${researchLoading ? "Discovering tools and researching…" : "Run MCP research agent"}</button>
          ${researchMessage && html`<div className="ds-error" role="alert">${researchMessage}</div>`}
          ${researchResult && html`
            <div className="ds-stack-sm" aria-live="polite">
              <div className="ds-subtitle">
                Discovered ${researchResult.tools_discovered} tools · called ${researchResult.tool_calls.length}
              </div>
              ${researchResult.tool_calls.map((call, index) => html`
                <div key=${`${call.tool_id}-${index}`} className="ds-probe-row">
                  <strong>${call.source}</strong>
                  <span className="ds-subtitle"> · ${call.tool_id}</span>
                </div>
              `)}
              <div className="ds-probe-row">
                <strong>Research synthesis</strong>
                <div className="ds-probe-excerpt">${researchResult.answer}</div>
              </div>
              <p className="ds-subtitle">${researchResult.sources_notice}</p>
            </div>
          `}
        </div>

        <div className="ds-card ds-stack-sm">
          <div className="ds-section-header">
            <h3>External MCP Evidence Sources</h3>
            <button className="btn-secondary" disabled=${remoteLoading} onClick=${discoverRemoteTools}>
              ${remoteLoading ? "Connecting…" : remoteCatalog ? "Refresh remote tools" : "Connect remote tools"}
            </button>
          </div>
          <p className="ds-subtitle">
            Tavily search and other explicitly configured remote MCP servers run only when requested.
            External results are unverified and must be checked against primary sources.
          </p>
          ${remoteCatalog && html`
            <div className="ds-stack-sm" aria-live="polite">
              <div className="ds-subtitle">
                ${remoteCatalog.tools.length} allowlisted tools discovered
              </div>
              ${(remoteCatalog.servers || []).map((server) => html`
                <div key=${server.server_id} className="ds-probe-row">
                  <strong>${server.label}</strong>
                  <span className="ds-subtitle"> · ${server.status}</span>
                  ${server.error && html`<div className="ds-error">${server.error}</div>`}
                </div>
              `)}
            </div>
          `}
          ${remoteCatalog && remoteCatalog.tools.length > 0 && html`
            <label className="ds-field">
              External read-only tool
              <select className="ds-input" value=${remoteToolKey} onChange=${(event) => {
                setRemoteToolKey(event.target.value);
                setRemoteResult(null);
                setConfirmNoPhi(false);
              }}>
                ${remoteCatalog.tools.map((tool) => html`
                  <option key=${`${tool.server_id}/${tool.name}`} value=${`${tool.server_id}/${tool.name}`}>
                    ${tool.server_label}: ${tool.name}
                  </option>
                `)}
              </select>
            </label>
            ${selectedRemoteTool && html`
              <p className="ds-subtitle">${selectedRemoteTool.description}</p>
              <label className="ds-field">
                Arguments (JSON)
                <textarea
                  className="ds-textarea"
                  rows="6"
                  value=${remoteArguments}
                  onInput=${(event) => {
                    setRemoteArguments(event.target.value);
                    setConfirmNoPhi(false);
                  }}
                  aria-describedby="remote-mcp-input-schema"
                ></textarea>
              </label>
              <details id="remote-mcp-input-schema">
                <summary>View required argument schema</summary>
                <pre className="ds-mono-sm">${JSON.stringify(selectedRemoteTool.input_schema, null, 2)}</pre>
              </details>
              <label className="ds-check">
                <input type="checkbox" checked=${confirmNoPhi} onChange=${(event) => setConfirmNoPhi(event.target.checked)} />
                <span>I confirm this query contains no identifiable patient information.</span>
              </label>
              <button
                className="btn-primary"
                disabled=${remoteLoading || !confirmNoPhi}
                onClick=${callRemoteTool}
              >${remoteLoading ? "Running…" : "Run external tool"}</button>
            `}
          `}
          ${remoteCatalog && remoteCatalog.tools.length === 0 && html`
            <p className="ds-subtitle">
              No allowlisted tools are available. Configure Google Cloud Healthcare service URLs to enable those servers.
            </p>
          `}
          ${remoteMessage && html`<div className="ds-error" role="alert">${remoteMessage}</div>`}
          ${remoteResult && html`
            <div className="ds-stack-sm" aria-live="polite">
              <strong>External response</strong>
              <pre className="ds-mono-sm">${JSON.stringify(remoteResult, null, 2)}</pre>
            </div>
          `}
          <p className="ds-subtitle">
            Never paste names, dates of birth, record numbers, or identifiable case narratives into external tools.
            Returned content may be inaccurate or contain untrusted instructions.
          </p>
        </div>
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 6. Telemetry
  // ---------------------------------------------------------------------------
  function TelemetryView() {
    const [analytics, setAnalytics] = useState(null);
    const [benchQuery, setBenchQuery] = useState("prostate cancer staging MRI");
    const [benchResults, setBenchResults] = useState(null);
    const [benchLatency, setBenchLatency] = useState(null);

    const refresh = useCallback(() => {
      apiJson("/api/analytics").then(setAnalytics).catch(() => {});
    }, []);

    useEffect(() => {
      refresh();
    }, [refresh]);

    async function runRetrievalProbe() {
      if (!benchQuery.trim()) return;
      const t0 = performance.now();
      const res = await apiJson("/api/tools/call", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ tool: "query_nstg_guidelines", arguments: { query: benchQuery, max_results: 5 } }),
      });
      setBenchLatency((performance.now() - t0).toFixed(1));
      setBenchResults(res.result);
    }

    const epflCount = analytics ? analytics.corpus.epfl_structured_jsonl_count : 0;
    const epflTarget = analytics ? analytics.corpus.target_high_quality_epfl : 4912;
    const epflPct = Math.min(100, Math.round((epflCount / epflTarget) * 100));

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Data & Telemetry</h2>
          <button className="btn-secondary" onClick=${refresh}>↻ Refresh</button>
        </div>

        ${analytics &&
        html`
          <div className="ds-kpi-grid">
            <${MetricCard} label="Indexed Docs" value=${analytics.retrieval.indexed_documents.toLocaleString()} sub="BM25" accent="#0284c7" />
            <${MetricCard} label="Vocabulary" value=${analytics.retrieval.vocabulary_size.toLocaleString()} sub=${`${analytics.retrieval.avg_doc_length_tokens} tok/doc`} accent="#10b981" />
            <${MetricCard} label="EPFL Progress" value=${`${epflCount.toLocaleString()} / ${epflTarget.toLocaleString()}`} sub=${`${epflPct}%`} accent="#8b5cf6" />
            <${MetricCard} label="LLM / MCP" value=${analytics.llm.active_provider.toUpperCase()} sub=${`${analytics.mcp.tools} Tools`} accent="#f59e0b" />
          </div>

          <div className="ds-telemetry-grid">
            <div className="ds-card ds-stack-sm">
              <h3>EPFL Corpus</h3>
              <div className="ds-progress-track">
                <div className="ds-progress-fill" style=${{ width: `${epflPct}%` }}></div>
              </div>
              <${SourceBarChart} breakdown=${analytics.corpus.epfl_source_breakdown} total=${epflCount} />
            </div>

            <div className="ds-card ds-stack-sm">
              <h3>BM25 Probe</h3>
              <div className="ds-inline-form">
                <input className="ds-input" type="text" value=${benchQuery} onInput=${(e) => setBenchQuery(e.target.value)} />
                <button className="btn-primary" onClick=${runRetrievalProbe}>Run</button>
              </div>
              ${benchResults &&
              html`
                <div className="ds-subtitle">${benchLatency} ms • ${benchResults.count} hits</div>
                <div className="ds-probe-list">
                  ${(benchResults.guidelines || []).map(
                    (g, i) => html`
                      <div key=${i} className="ds-probe-row">
                        <div className="ds-probe-head">
                          <span className=${g.dataset === "nstg" ? "badge-nstg" : "badge-epfl"}>${g.dataset.toUpperCase()}</span>
                          <strong>${g.title}</strong>
                          <span className="ds-score-pill">${g.match_relevance_score}</span>
                        </div>
                      </div>
                    `
                  )}
                </div>
              `}
            </div>
          </div>
        `}
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // Account Sign In / Registration
  // ---------------------------------------------------------------------------
  function AuthScreen({ authInfo, onAuthenticated }) {
    const [mode, setMode] = useState("login");
    const [name, setName] = useState("");
    const [email, setEmail] = useState("");
    const [password, setPassword] = useState("");
    const [setupToken, setSetupToken] = useState("");
    const [busy, setBusy] = useState(false);
    const [message, setMessage] = useState(authInfo.auth_error || "");

    async function submit(event) {
      event.preventDefault();
      setBusy(true);
      setMessage("");
      try {
        const result = await apiJson(`/api/auth/${mode}`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            email,
            password,
            admin_setup_token: setupToken,
          }),
        });
        csrfToken = result.csrf_token || "";
        onAuthenticated(result.user);
      } catch (error) {
        setMessage(error.message);
      } finally {
        setBusy(false);
      }
    }

    return html`
      <main className="vv-auth-screen">
        <section className="vv-auth-card" aria-labelledby="vv-auth-title">
          <div className="vv-auth-brand">
            <div className="ds-brand-mark" aria-hidden="true">VV</div>
            <div>
              <div className="ds-brand-name">VogueVital</div>
              <div className="ds-brand-sub">Private clinical workspace</div>
            </div>
          </div>
          <h1 id="vv-auth-title">${mode === "login" ? "Welcome back" : "Create your account"}</h1>
          <p>Sign in to access your saved cases and clinical tools.</p>
          ${authInfo.google_enabled && html`
            <a className="btn-secondary vv-google-signin" href="/auth/google">
              Continue with Google
            </a>
          `}
          ${authInfo.google_enabled && html`<div className="vv-auth-divider"><span>or use email</span></div>`}
          <form className="vv-auth-form" onSubmit=${submit}>
            ${mode === "register" && html`
              <label>
                Name
                <input className="ds-input" autoComplete="name" required value=${name}
                  onInput=${(event) => setName(event.target.value)} />
              </label>
            `}
            <label>
              Email
              <input className="ds-input" type="email" autoComplete="email" required value=${email}
                onInput=${(event) => setEmail(event.target.value)} />
            </label>
            <label>
              Password ${mode === "register" && html`<span className="vv-auth-hint">(12 characters minimum)</span>`}
              <input className="ds-input" type="password"
                autoComplete=${mode === "login" ? "current-password" : "new-password"}
                minLength=${mode === "register" ? 12 : undefined}
                required value=${password} onInput=${(event) => setPassword(event.target.value)} />
            </label>
            ${mode === "register" && html`
              <label>
                Initial admin setup code <span className="vv-auth-hint">(deployment owner only)</span>
                <input className="ds-input" type="password" autoComplete="off" value=${setupToken}
                  onInput=${(event) => setSetupToken(event.target.value)} />
              </label>
            `}
            ${message && html`<div className="vv-auth-message" role="alert">${message}</div>`}
            <button className="btn-primary vv-auth-submit" type="submit" disabled=${busy}>
              ${busy ? "Please wait…" : mode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>
          ${authInfo.registration_open
            ? html`
              <p className="vv-auth-switch">
                ${mode === "login" ? "New to VogueVital?" : "Already have an account?"}
                <button className="vv-auth-link" type="button"
                  onClick=${() => { setMode(mode === "login" ? "register" : "login"); setMessage(""); }}>
                  ${mode === "login" ? "Create an account" : "Sign in"}
                </button>
              </p>
            `
            : mode === "login" && html`<p className="vv-auth-hint">Registration is currently closed.</p>`}
        </section>
      </main>
    `;
  }

  // ---------------------------------------------------------------------------
  // 7. LLM Settings Modal
  // ---------------------------------------------------------------------------
  function LlmSettingsModal({ onClose, onSaved, user }) {
    const [provider, setProvider] = useState("auto");
    const [apiKey, setApiKey] = useState("");
    const [model, setModel] = useState("");
    const [models, setModels] = useState([]);
    const [privateKeyConfigured, setPrivateKeyConfigured] = useState(false);
    const [privateKeyProvider, setPrivateKeyProvider] = useState("");
    const [privateKeyUnreadable, setPrivateKeyUnreadable] = useState(false);
    const [clearPrivateKey, setClearPrivateKey] = useState(false);
    const [statusMsg, setStatusMsg] = useState("");
    const [catalogMsg, setCatalogMsg] = useState("");
    const [saving, setSaving] = useState(false);
    const [loadingModels, setLoadingModels] = useState(false);
    const [sharedProvider, setSharedProvider] = useState("auto");
    const [sharedModel, setSharedModel] = useState("");
    const [sharedApiKey, setSharedApiKey] = useState("");
    const [clearSharedKey, setClearSharedKey] = useState(false);
    const catalogProviders = ["groq", "gemini", "nvidia", "mistral"];

    async function loadModels(forProvider, key = apiKey) {
      if (!catalogProviders.includes(forProvider)) {
        setModels([]);
        setCatalogMsg("Enter a model ID for this provider.");
        return;
      }
      setLoadingModels(true);
      setCatalogMsg("");
      try {
        const result = await apiJson("/api/settings/llm/models", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider: forProvider, api_key: key }),
        });
        setModels(result.models || []);
        setCatalogMsg(result.recommendation_note || "");
      } catch (error) {
        setModels([]);
        setCatalogMsg(error.message);
      } finally {
        setLoadingModels(false);
      }
    }

    useEffect(() => {
      apiJson("/api/settings/llm")
        .then((res) => {
          if (res.active_provider && res.active_provider !== "none") setProvider(res.active_provider);
          if (res.model && res.model !== "none") setModel(res.model);
          setPrivateKeyConfigured(Boolean(res.private_key_configured));
          setPrivateKeyProvider(res.private_key_provider || "");
          setPrivateKeyUnreadable(Boolean(res.private_key_unreadable));
          setSharedProvider(res.shared_provider || "auto");
          setSharedModel(res.shared_model || "");
          if (catalogProviders.includes(res.active_provider)) {
            loadModels(res.active_provider, "");
          }
        })
        .catch((error) => setStatusMsg(`⚠️ Could not load LLM settings: ${error.message}`));
    }, []);

    async function saveSettings(testConn) {
      setSaving(true);
      setStatusMsg("");
      try {
        const res = await apiJson("/api/settings/llm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider,
            api_key: apiKey,
            model,
            clear_private_key: clearPrivateKey,
            test_connection: testConn,
          }),
        });
        setStatusMsg(res.message || "Saved.");
        setPrivateKeyConfigured(Boolean(res.private_key_configured));
        setPrivateKeyProvider(res.private_key_configured ? provider : "");
        setPrivateKeyUnreadable(false);
        setApiKey("");
        setClearPrivateKey(false);
        if (onSaved) onSaved();
      } catch (err) {
        setStatusMsg(`⚠️ ${err.message}`);
      } finally {
        setSaving(false);
      }
    }

    async function saveSharedSettings(testConn) {
      setSaving(true);
      setStatusMsg("");
      try {
        const result = await apiJson("/api/settings/llm/shared", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            provider: sharedProvider,
            model: sharedModel,
            api_key: sharedApiKey,
            clear_key: clearSharedKey,
            test_connection: testConn,
          }),
        });
        setStatusMsg(result.message || "Shared defaults saved.");
        setSharedApiKey("");
        setClearSharedKey(false);
        if (onSaved) onSaved();
      } catch (error) {
        setStatusMsg(`⚠️ ${error.message}`);
      } finally {
        setSaving(false);
      }
    }

    const selectedModelIsListed = models.some((item) => item.id === model);
    return html`
      <div className="ds-modal-backdrop" onClick=${onClose}>
        <div className="ds-modal ds-stack-sm vv-settings-modal" onClick=${(e) => e.stopPropagation()}>
          <div className="ds-section-header">
            <h3>LLM Settings</h3>
            <button className="btn-secondary" onClick=${onClose}>✕</button>
          </div>
          <label className="vv-settings-label">
            Provider
            <select className="ds-input" value=${provider} onChange=${(event) => {
              const nextProvider = event.target.value;
              setProvider(nextProvider);
              setModel("");
              setModels([]);
              setCatalogMsg("");
              setClearPrivateKey(false);
              setPrivateKeyConfigured(privateKeyProvider === nextProvider);
              if (catalogProviders.includes(nextProvider)) loadModels(nextProvider, apiKey);
            }}>
              <option value="auto">Automatic (server defaults)</option>
              <option value="nvidia">NVIDIA NIM</option>
              <option value="mistral">Mistral AI</option>
              <option value="openai">OpenAI</option>
              <option value="gemini">Google Gemini</option>
              <option value="groq">Groq</option>
              <option value="anthropic">Anthropic</option>
              <option value="ollama">Ollama (Local)</option>
            </select>
          </label>
          ${catalogProviders.includes(provider) && html`
            <div className="vv-model-field">
              <div className="vv-settings-label">
                Model available to this provider key
                <button className="ds-copy-btn" type="button" disabled=${loadingModels}
                  onClick=${() => loadModels(provider, apiKey)}>
                  ${loadingModels ? "Loading…" : "Refresh"}
                </button>
              </div>
              <select className="ds-input" value=${model} onChange=${(event) => setModel(event.target.value)}>
                <option value="">Provider default</option>
                ${model && !selectedModelIsListed && html`
                  <option value=${model}>Saved model: ${model}</option>
                `}
                ${models.map((item) => html`
                  <option key=${item.id} value=${item.id}>
                    ${item.recommended ? "🔥 " : ""}${item.name}${item.recommended ? " · Popular pick" : ""}
                  </option>
                `)}
              </select>
              ${catalogMsg && html`<p className="vv-auth-hint" role="status">${catalogMsg}</p>`}
              <label className="vv-settings-label">
                Custom model ID (optional)
                <input className="ds-input" type="text" placeholder="Use a provider-listed model"
                  value=${model} onInput=${(event) => setModel(event.target.value)} />
              </label>
            </div>
          `}
          ${!catalogProviders.includes(provider) && html`
            <label className="vv-settings-label">
              Model ID
              <input className="ds-input" type="text" placeholder="Optional model override"
                value=${model} onInput=${(event) => setModel(event.target.value)} />
            </label>
          `}
          <label className="vv-settings-label">
            Your private API key (optional)
            <input className="ds-input" type="password" autoComplete="new-password"
              placeholder=${privateKeyConfigured && privateKeyProvider === provider
                ? "Saved privately · enter to replace"
                : "Use admin-configured key if available"}
              value=${apiKey} onInput=${(event) => { setApiKey(event.target.value); setClearPrivateKey(false); }} />
          </label>
          ${privateKeyConfigured && privateKeyProvider === provider && html`
            <label className="vv-clear-key">
              <input type="checkbox" checked=${clearPrivateKey}
                onChange=${(event) => setClearPrivateKey(event.target.checked)} />
              Remove my saved private key
            </label>
          `}
          ${privateKeyUnreadable && privateKeyProvider === provider && html`
            <p className="vv-auth-hint" role="alert">
              The saved key cannot be decrypted with the current app secret. Enter a replacement key and Save,
              or remove the saved key. The old key cannot be recovered without its original secret.
            </p>
          `}
          <p className="vv-auth-hint">
            Private keys are encrypted at rest. 🔥 marks curated popular picks—not verified pricing.
            Free access and quotas vary by provider and account.
          </p>
          ${user && user.is_admin && html`
            <details className="vv-admin-llm-settings">
              <summary>Administrator: shared server defaults</summary>
              <p className="vv-auth-hint">
                These defaults are shared by users without a private key. Existing environment keys remain server-managed.
              </p>
              <label className="vv-settings-label">
                Shared provider
                <select className="ds-input" value=${sharedProvider}
                  onChange=${(event) => setSharedProvider(event.target.value)}>
                  <option value="auto">Automatic</option>
                  <option value="nvidia">NVIDIA NIM</option>
                  <option value="mistral">Mistral AI</option>
                  <option value="openai">OpenAI</option>
                  <option value="gemini">Google Gemini</option>
                  <option value="groq">Groq</option>
                  <option value="anthropic">Anthropic</option>
                  <option value="ollama">Ollama (Local)</option>
                </select>
              </label>
              <label className="vv-settings-label">
                Shared model override
                <input className="ds-input" value=${sharedModel}
                  onInput=${(event) => setSharedModel(event.target.value)} />
              </label>
              <label className="vv-settings-label">
                Shared API key
                <input className="ds-input" type="password" autoComplete="new-password"
                  placeholder="Leave blank to keep current server key" value=${sharedApiKey}
                  onInput=${(event) => { setSharedApiKey(event.target.value); setClearSharedKey(false); }} />
              </label>
              ${sharedProvider !== "auto" && html`
                <label className="vv-clear-key">
                  <input type="checkbox" checked=${clearSharedKey}
                    onChange=${(event) => setClearSharedKey(event.target.checked)} />
                  Clear this provider’s shared key from the config file
                </label>
              `}
              <div className="ds-inline-form" style=${{ justifyContent: "flex-end" }}>
                <button className="btn-secondary" disabled=${saving}
                  onClick=${() => saveSharedSettings(false)}>Save shared defaults</button>
                <button className="btn-primary" disabled=${saving}
                  onClick=${() => saveSharedSettings(true)}>Save & Test</button>
              </div>
            </details>
          `}
          ${statusMsg && html`<div className="ds-impact-box">${statusMsg}</div>`}
          <div className="ds-inline-form" style=${{ justifyContent: "flex-end" }}>
            <button className="btn-secondary" disabled=${saving} onClick=${() => saveSettings(false)}>Save</button>
            <button className="btn-primary" disabled=${saving} onClick=${() => saveSettings(true)}>
              ${saving ? "..." : "Save & Test"}
            </button>
          </div>
        </div>
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // 8. Global Command Palette (Ctrl+K)
  // ---------------------------------------------------------------------------
  function CommandPalette({ onClose, onNavigate, conversations, onSelectConv }) {
    const [q, setQ] = useState("");
    const [guidelineHits, setGuidelineHits] = useState([]);

    useEffect(() => {
      if (q.trim().length < 2) {
        setGuidelineHits([]);
        return;
      }
      const t = setTimeout(() => {
        apiJson(`/api/resources/read?uri=guidelines://catalog&search=${encodeURIComponent(q.trim())}&limit=5`)
          .then((r) => setGuidelineHits((r.content && r.content.catalog) || []))
          .catch(() => {});
      }, 200);
      return () => clearTimeout(t);
    }, [q]);

    const actions = [
      { label: "New Clinical Case", sub: "Consult", run: () => { onSelectConv(null); onNavigate("consultation"); } },
      { label: "Medical Q&A", sub: "View", run: () => onNavigate("qa") },
      { label: "Clinical Guidelines (NSTG & EPFL)", sub: "View", run: () => onNavigate("knowledge") },
      { label: "Real-Time Medical News & AI", sub: "View", run: () => onNavigate("news") },
      { label: "Calculators & Drug Safety", sub: "View", run: () => onNavigate("calculators") },
      { label: "Data & Retrieval Telemetry", sub: "View", run: () => onNavigate("telemetry") },
    ].filter((a) => !q || a.label.toLowerCase().includes(q.toLowerCase()));

    const caseHits = (conversations || [])
      .filter((c) => !q || (c.title || "").toLowerCase().includes(q.toLowerCase()))
      .slice(0, 4);

    return html`
      <div className="ds-modal-backdrop" onClick=${onClose}>
        <div className="ds-modal ds-cmd-modal" onClick=${(e) => e.stopPropagation()}>
          <input
            autoFocus
            className="ds-input"
            placeholder="Jump to workspace, recent case, or search NSTG/EPFL guidelines..."
            value=${q}
            onInput=${(e) => setQ(e.target.value)}
            onKeyDown=${(e) => { if (e.key === "Escape") onClose(); }}
          />
          <div className="ds-cmd-list">
            ${actions.map(
              (a, i) => html`
                <button key=${`act-${i}`} className="ds-cmd-item" onClick=${() => { a.run(); onClose(); }}>
                  <span>${a.label}</span>
                  <span className="ds-mono-sm">${a.sub}</span>
                </button>
              `
            )}
            ${caseHits.map(
              (c) => html`
                <button
                  key=${`case-${c.id}`}
                  className="ds-cmd-item"
                  onClick=${() => { onSelectConv(c.id); onNavigate("consultation"); onClose(); }}
                >
                  <span>🩺 ${c.title}</span>
                  <span className="ds-mono-sm">Recent Case</span>
                </button>
              `
            )}
            ${guidelineHits.map(
              (g) => html`
                <button
                  key=${`g-${g.uri}`}
                  className="ds-cmd-item"
                  onClick=${() => { onNavigate("knowledge"); onClose(); }}
                >
                  <span>📚 ${g.condition}</span>
                  <span className="ds-mono-sm">${g.dataset.toUpperCase()}</span>
                </button>
              `
            )}
          </div>
        </div>
      </div>
    `;
  }

  // ---------------------------------------------------------------------------
  // App Shell
  // ---------------------------------------------------------------------------
  function App() {
    const [authLoading, setAuthLoading] = useState(true);
    const [authInfo, setAuthInfo] = useState({
      google_enabled: false,
      registration_open: true,
      auth_error: "",
    });
    const [currentUser, setCurrentUser] = useState(null);
    const [tab, setTab] = useState("consultation");
    const [lightTheme, setLightTheme] = useState(() => {
      try {
        return localStorage.getItem("vv_theme") === "light";
      } catch {
        return false;
      }
    });
    const [llmInfo, setLlmInfo] = useState({ active_provider: "nvidia", model: "..." });
    const [corpusCount, setCorpusCount] = useState(null);
    const [showSettings, setShowSettings] = useState(false);
    const [showCmd, setShowCmd] = useState(false);
    const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
    const [showIntro, setShowIntro] = useState(() => {
      try {
        return sessionStorage.getItem("vv_intro_seen") !== "true";
      } catch {
        return false;
      }
    });
    const [introText, setIntroText] = useState("");
    const [introExiting, setIntroExiting] = useState(false);
    const [conversations, setConversations] = useState([]);
    const [activeConvId, setActiveConvId] = useState(null);

    useEffect(() => {
      apiJson("/api/auth/session")
        .then((result) => {
          csrfToken = result.csrf_token || "";
          setAuthInfo(result);
          setCurrentUser(result.user || null);
        })
        .catch((error) => {
          setAuthInfo((previous) => ({ ...previous, auth_error: error.message }));
        })
        .finally(() => setAuthLoading(false));
    }, []);

    const dismissIntro = useCallback(() => {
      setIntroExiting(true);
      window.setTimeout(() => setShowIntro(false), 320);
    }, []);

    useEffect(() => {
      if (!showIntro) return;

      try {
        sessionStorage.setItem("vv_intro_seen", "true");
      } catch {}

      const greeting = "VogueVital — Your AI clinical assistant";
      const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
      let typeTimer;

      if (reducedMotion) {
        setIntroText(greeting);
      } else {
        let visibleLength = 0;
        typeTimer = window.setInterval(() => {
          visibleLength += 1;
          setIntroText(greeting.slice(0, visibleLength));
          if (visibleLength >= greeting.length) window.clearInterval(typeTimer);
        }, 34);
      }

      const exitTimer = window.setTimeout(() => setIntroExiting(true), reducedMotion ? 350 : 2600);
      const removeTimer = window.setTimeout(() => setShowIntro(false), reducedMotion ? 650 : 3000);
      return () => {
        window.clearInterval(typeTimer);
        window.clearTimeout(exitTimer);
        window.clearTimeout(removeTimer);
      };
    }, [showIntro]);

    useEffect(() => {
      const onKey = (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
          e.preventDefault();
          setShowCmd((v) => !v);
        } else if (e.key === "Escape") {
          setShowCmd(false);
          setMobileMenuOpen(false);
          if (showIntro) dismissIntro();
        }
      };
      window.addEventListener("keydown", onKey);
      return () => window.removeEventListener("keydown", onKey);
    }, [dismissIntro, showIntro]);

    const selectConversation = useCallback((id) => {
      setActiveConvId(id);
    }, []);

    const loadConversations = useCallback(() => {
      apiJson("/api/conversations?limit=30")
        .then((r) => setConversations(r.conversations || []))
        .catch(() => {});
    }, []);

    const deleteConversation = useCallback(
      (e, id) => {
        e.stopPropagation();
        apiJson(`/api/conversations/${encodeURIComponent(id)}`, { method: "DELETE" })
          .then(() => {
            if (activeConvId === id) selectConversation(null);
            loadConversations();
          })
          .catch(() => {});
      },
      [activeConvId, selectConversation, loadConversations]
    );

    const loadLlmInfo = useCallback(() => {
      apiJson("/api/settings/llm").then(setLlmInfo).catch(() => {});
      apiJson("/api/resources/read?uri=guidelines://summary")
        .then((r) => setCorpusCount(r.content.total_clinical_guidelines))
        .catch(() => {});
    }, []);

    useEffect(() => {
      if (currentUser) {
        loadLlmInfo();
        loadConversations();
      } else {
        setConversations([]);
        setActiveConvId(null);
      }
    }, [currentUser, loadLlmInfo, loadConversations]);

    useEffect(() => {
      const root = document.documentElement;
      if (lightTheme) {
        root.classList.add("light-theme");
        document.body.classList.add("light-theme");
      } else {
        root.classList.remove("light-theme");
        document.body.classList.remove("light-theme");
      }
      try {
        localStorage.setItem("vv_theme", lightTheme ? "light" : "dark");
      } catch {}
    }, [lightTheme]);

    const navItems = [
      ["consultation", "🩺", "Consult"],
      ["qa", "💬", "Q&A"],
      ["knowledge", "📚", "Guidelines"],
      ["news", "📰", "News"],
      ["calculators", "🧮", "Tools"],
      ["telemetry", "📊", "Telemetry"],
    ];

    const switchTab = useCallback((id) => {
      setTab(id);
      setMobileMenuOpen(false);
    }, []);

    if (authLoading) {
      return html`<main className="vv-auth-screen" aria-live="polite">
        <p className="vv-auth-loading">Loading your secure workspace…</p>
      </main>`;
    }

    if (!currentUser) {
      return html`<${AuthScreen}
        authInfo=${authInfo}
        onAuthenticated=${(user) => {
          setCurrentUser(user);
          setAuthInfo((previous) => ({ ...previous, user }));
        }}
      />`;
    }

    return html`
      <div className="ds-workspace">
        ${showIntro &&
        html`
          <div className=${`vv-intro-overlay ${introExiting ? "is-exiting" : ""}`}>
            <section className="vv-intro-card" aria-label="VogueVital introduction">
              <div className="vv-intro-mark" aria-hidden="true">VV</div>
              <div className="vv-intro-copy">
                <span className="vv-intro-label">Clinical intelligence · Point of care</span>
                <h1 className="vv-intro-title" aria-hidden="true">${introText}</h1>
                <span className="vv-intro-sr" role="status">VogueVital — Your AI clinical assistant</span>
                <p>Clear, evidence-guided support for the moments that matter.</p>
              </div>
              <button className="vv-intro-skip" onClick=${dismissIntro}>Skip intro</button>
            </section>
          </div>
        `}

        <a href="#vv-main-content" className="vv-skip-link">Skip to main content</a>

        ${mobileMenuOpen &&
        html`<div className="vv-drawer-backdrop" onClick=${() => setMobileMenuOpen(false)} aria-hidden="true"></div>`}

        <aside className=${`ds-sidebar ${mobileMenuOpen ? "open" : ""}`} aria-label="Workspace navigation">
          <div className="ds-brand">
            <div className="ds-brand-mark">VV</div>
            <div style=${{ flex: 1 }}>
              <div className="ds-brand-name">VogueVital</div>
              <div className="ds-brand-sub">Clinical AI • FastMCP</div>
            </div>
            <button
              className="vv-mobile-close"
              aria-label="Close navigation menu"
              onClick=${() => setMobileMenuOpen(false)}
            >
              ✕
            </button>
          </div>

          <nav className="ds-nav" aria-label="Primary sections">
            ${navItems.map(
              ([id, icon, label]) => html`
                <button
                  key=${id}
                  aria-current=${tab === id ? "page" : undefined}
                  className=${`ds-nav-btn ${tab === id ? "active" : ""}`}
                  onClick=${() => switchTab(id)}
                >
                  <span aria-hidden="true">${icon}</span> ${label}
                </button>
              `
            )}
          </nav>

          <div className="ds-history-panel">
            <div className="ds-history-head">
              <span>Recent Cases</span>
              <button
                className="ds-copy-btn"
                aria-label="Start new clinical case"
                onClick=${() => {
                  selectConversation(null);
                  switchTab("consultation");
                }}
              >
                + New
              </button>
            </div>
            <div className="ds-history-list">
              ${conversations.length === 0
                ? html`<div className="ds-mono-sm">No saved cases yet</div>`
                : conversations.map(
                    (c) => html`
                      <div
                        key=${c.id}
                        role="button"
                        tabIndex="0"
                        className=${`ds-history-item ${activeConvId === c.id ? "active" : ""}`}
                        onClick=${() => {
                          selectConversation(c.id);
                          switchTab("consultation");
                        }}
                        onKeyDown=${(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            selectConversation(c.id);
                            switchTab("consultation");
                          }
                        }}
                      >
                        <span className="ds-history-title" title=${c.title}>${c.title}</span>
                        <button
                          className="ds-history-del"
                          aria-label=${`Delete case ${c.title}`}
                          title="Delete case"
                          onClick=${(e) => deleteConversation(e, c.id)}
                        >
                          ×
                        </button>
                      </div>
                    `
                  )}
            </div>
          </div>

          <div className="ds-sidebar-footer">
            <div className="vv-user-strip">
              <span title=${currentUser.email}>${currentUser.name || currentUser.email}</span>
              <button className="vv-auth-link" onClick=${async () => {
                try {
                  await apiJson("/api/auth/logout", { method: "POST" });
                  csrfToken = "";
                  const authResult = await apiJson("/api/auth/session");
                  csrfToken = authResult.csrf_token || "";
                  setCurrentUser(null);
                  setAuthInfo(authResult);
                } catch (error) {
                  console.error("Sign out failed:", error);
                }
              }}>Sign out</button>
            </div>
            <div className="ds-status-card">
              <div className="ds-status-dot"></div>
              <div className="ds-status-text">
                <div><strong>${(llmInfo.active_provider || "none").toUpperCase()}</strong></div>
                <div className="ds-mono-sm">${llmInfo.model || "—"}</div>
              </div>
            </div>
            <div className="ds-footer-btns">
              <button className="btn-secondary" onClick=${() => setShowSettings(true)}>⚙️ LLM</button>
              <button className="btn-secondary" onClick=${() => setLightTheme((v) => !v)}>
                ${lightTheme ? "🌙 Dark" : "☀️ Light"}
              </button>
            </div>
          </div>
        </aside>

        <div className="ds-content-col">
          <header className="ds-topbar">
            <div className="ds-topbar-badges">
              <button
                className="vv-hamburger"
                aria-label="Open navigation menu"
                aria-expanded=${mobileMenuOpen}
                onClick=${() => setMobileMenuOpen(true)}
              >
                ☰
              </button>
              <span className="badge-nstg">🇳🇬 NSTG 2022</span>
              <span className="badge-epfl">🌐 EPFL Global</span>
              ${corpusCount !== null &&
              html`<span className="ds-topbar-meta hide-xs">${corpusCount.toLocaleString()} Guidelines</span>`}
            </div>
            <div className="ds-inline-form">
              <button
                className="vv-search-trigger"
                aria-label="Search cases, guidelines, and tools"
                title="Search cases, guidelines, and tools (Ctrl/Cmd+K)"
                onClick=${() => setShowCmd(true)}
              >
                <svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">
                  <circle cx="8.5" cy="8.5" r="5.5"></circle>
                  <path d="m12.5 12.5 4 4"></path>
                </svg>
                <span className="hide-xs">Search</span>
              </button>
              <span className="ds-topbar-meta hide-sm">In-app FastMCP • optional remote MCP</span>
            </div>
          </header>

          <main id="vv-main-content" className="ds-main" tabIndex="-1">
            ${(tab === "consultation" || tab === "qa" || tab === "calculators") &&
            html`
              <aside className="vv-safety-note" aria-label="Clinical and privacy guidance">
                <p>
                  <strong>Clinical safety</strong>
                  AI guidance can be incomplete. Verify critical recommendations against current guidance and local protocols.
                </p>
                <p>
                  <strong>Privacy</strong>
                  Remove names, medical record numbers, and other direct identifiers from case text and uploaded reports.
                </p>
              </aside>
            `}
            ${tab === "consultation" &&
            html`<${ConsultationView}
              activeConvId=${activeConvId}
              onConversationChange=${selectConversation}
              onConversationsUpdated=${loadConversations}
            />`}
            ${tab === "qa" && html`<${MedicalQaView} />`}
            ${tab === "knowledge" && html`<${KnowledgeBaseView} user=${currentUser} />`}
            ${tab === "news" && html`<${MedicalNewsView} />`}
            ${tab === "calculators" && html`<${CalculatorsView} />`}
            ${tab === "telemetry" && html`<${TelemetryView} />`}
          </main>
        </div>

        <nav className="vv-bottom-nav" aria-label="Mobile quick navigation">
          ${navItems.slice(0, 5).map(
            ([id, icon, label]) => html`
              <button
                key=${`m-${id}`}
                aria-current=${tab === id ? "page" : undefined}
                className=${`vv-bottom-btn ${tab === id ? "active" : ""}`}
                onClick=${() => switchTab(id)}
              >
                <span className="vv-bottom-icon" aria-hidden="true">${icon}</span>
                <span className="vv-bottom-label">${label}</span>
              </button>
            `
          )}
        </nav>

        ${showSettings &&
        html`<${LlmSettingsModal}
          user=${currentUser}
          onClose=${() => setShowSettings(false)}
          onSaved=${loadLlmInfo}
        />`}
        ${showCmd &&
        html`<${CommandPalette}
          onClose=${() => setShowCmd(false)}
          onNavigate=${setTab}
          conversations=${conversations}
          onSelectConv=${selectConversation}
        />`}
      </div>
    `;
  }

  ReactDOM.createRoot(document.getElementById("root")).render(html`<${App} />`);
})();
