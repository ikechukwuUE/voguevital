/* VogueVital Medical CDSS — Minimal, Clinician-First React 18 UI */
(function () {
  const { useState, useEffect, useRef, useCallback } = React;
  const html = htm.bind(React.createElement);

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
    const res = await fetch(url, options);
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
        const resp = await fetch("/api/chat/stream", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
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

        const res = finalPayload || {};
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
          headers: { "Content-Type": "application/json" },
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
              const resp = await fetch("/api/voice/transcribe", { method: "POST", body: fd });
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
          <h2>Clinical Consultation</h2>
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

        <div className="chat-feed" ref=${feedRef}>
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
            className="btn-secondary"
            title="Upload lab or investigation report image"
            onClick=${() => fileInputRef.current && fileInputRef.current.click()}
          >
            📎 Report
          </button>
          <button
            className=${`btn-secondary ${recording ? "ds-mic-recording" : ""}`}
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
  function KnowledgeBaseView() {
    const [summary, setSummary] = useState(null);
    const [dataset, setDataset] = useState("all");
    const [search, setSearch] = useState("");
    const [debouncedSearch, setDebouncedSearch] = useState("");
    const [catalog, setCatalog] = useState([]);
    const [totalMatches, setTotalMatches] = useState(0);
    const [offset, setOffset] = useState(0);
    const [selectedDoc, setSelectedDoc] = useState(null);
    const [loadingDoc, setLoadingDoc] = useState(false);
    const limit = 40;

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
        .catch(() => {});
    }, []);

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
        .catch(() => {});
    }, [dataset, debouncedSearch, offset]);

    async function openGuideline(uri) {
      setLoadingDoc(true);
      try {
        const res = await apiJson(`/api/resources/read?uri=${encodeURIComponent(uri)}`);
        setSelectedDoc(res.content);
      } catch (err) {
        setSelectedDoc({ error: err.message });
      } finally {
        setLoadingDoc(false);
      }
    }

    return html`
      <div className="ds-panel-stack">
        <div className="ds-section-header">
          <h2>Guidelines</h2>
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
                    key=${item.uri + item.condition}
                    className=${`ds-kb-item ${selectedDoc && selectedDoc.uri === item.uri ? "active" : ""}`}
                    onClick=${() => openGuideline(item.uri)}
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
                      </div>
                      <h3 style=${{ margin: "12px 0 16px" }}>${selectedDoc.condition}</h3>
                      <${ClinicalMessageBody} text=${selectedDoc.full_text || ""} />
                    </div>
                  `
              : html`<div className="ds-empty">Select a guideline to read.</div>`}
          </div>
        </div>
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
  // 7. LLM Settings Modal
  // ---------------------------------------------------------------------------
  function LlmSettingsModal({ onClose, onSaved }) {
    const [provider, setProvider] = useState("nvidia");
    const [apiKey, setApiKey] = useState("");
    const [model, setModel] = useState("");
    const [statusMsg, setStatusMsg] = useState("");
    const [saving, setSaving] = useState(false);

    useEffect(() => {
      apiJson("/api/settings/llm")
        .then((res) => {
          if (res.active_provider && res.active_provider !== "none") setProvider(res.active_provider);
          if (res.model && res.model !== "none") setModel(res.model);
        })
        .catch(() => {});
    }, []);

    async function saveSettings(testConn) {
      setSaving(true);
      setStatusMsg("");
      try {
        const res = await apiJson("/api/settings/llm", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ provider, api_key: apiKey, model, test_connection: testConn }),
        });
        setStatusMsg(res.message || "Saved.");
        if (onSaved) onSaved();
      } catch (err) {
        setStatusMsg(`⚠️ ${err.message}`);
      } finally {
        setSaving(false);
      }
    }

    return html`
      <div className="ds-modal-backdrop" onClick=${onClose}>
        <div className="ds-modal ds-stack-sm" onClick=${(e) => e.stopPropagation()}>
          <div className="ds-section-header">
            <h3>LLM Settings</h3>
            <button className="btn-secondary" onClick=${onClose}>✕</button>
          </div>
          <select className="ds-input" value=${provider} onChange=${(e) => setProvider(e.target.value)}>
            <option value="nvidia">NVIDIA NIM</option>
            <option value="mistral">Mistral AI</option>
            <option value="openai">OpenAI</option>
            <option value="gemini">Google Gemini</option>
            <option value="groq">Groq</option>
            <option value="anthropic">Anthropic</option>
            <option value="ollama">Ollama (Local)</option>
          </select>
          <input className="ds-input" type="text" placeholder="Model override" value=${model} onInput=${(e) => setModel(e.target.value)} />
          <input className="ds-input" type="password" placeholder="API Key (optional)" value=${apiKey} onInput=${(e) => setApiKey(e.target.value)} />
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
    const [conversations, setConversations] = useState([]);
    const [activeConvId, setActiveConvId] = useState(null);

    useEffect(() => {
      const onKey = (e) => {
        if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
          e.preventDefault();
          setShowCmd((v) => !v);
        }
      };
      window.addEventListener("keydown", onKey);
      return () => window.removeEventListener("keydown", onKey);
    }, []);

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
      loadLlmInfo();
      loadConversations();
    }, [loadLlmInfo, loadConversations]);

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
      ["consultation", "🩺 Consult"],
      ["qa", "💬 Q&A"],
      ["knowledge", "📚 Guidelines"],
      ["news", "📰 News & AI"],
      ["calculators", "🧮 Calculators"],
      ["telemetry", "📊 Telemetry"],
    ];

    return html`
      <div className="ds-workspace">
        <aside className="ds-sidebar">
          <div className="ds-brand">
            <div className="ds-brand-mark">VV</div>
            <div>
              <div className="ds-brand-name">VogueVital</div>
              <div className="ds-brand-sub">CDSS • FastMCP</div>
            </div>
          </div>

          <nav className="ds-nav">
            ${navItems.map(
              ([id, label]) => html`
                <button
                  key=${id}
                  className=${`ds-nav-btn ${tab === id ? "active" : ""}`}
                  onClick=${() => setTab(id)}
                >
                  ${label}
                </button>
              `
            )}
          </nav>

          <div className="ds-history-panel">
            <div className="ds-history-head">
              <span>Recent Cases</span>
              <button
                className="ds-copy-btn"
                onClick=${() => {
                  selectConversation(null);
                  setTab("consultation");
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
                        className=${`ds-history-item ${activeConvId === c.id ? "active" : ""}`}
                        onClick=${() => {
                          selectConversation(c.id);
                          setTab("consultation");
                        }}
                      >
                        <span className="ds-history-title" title=${c.title}>${c.title}</span>
                        <button
                          className="ds-history-del"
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
            <div className="ds-status-card">
              <div className="ds-status-dot"></div>
              <div className="ds-status-text">
                <div><strong>${(llmInfo.active_provider || "none").toUpperCase()}</strong></div>
                <div className="ds-mono-sm">${llmInfo.model || "—"}</div>
              </div>
            </div>
            <button className="btn-secondary" style=${{ width: "100%" }} onClick=${() => setShowSettings(true)}>⚙️ LLM</button>
            <button className="btn-secondary" style=${{ width: "100%" }} onClick=${() => setLightTheme((v) => !v)}>
              ${lightTheme ? "🌙 Dark" : "☀️ Light"}
            </button>
          </div>
        </aside>

        <div className="ds-content-col">
          <header className="ds-topbar">
            <div className="ds-topbar-badges">
              <span className="badge-nstg">🇳🇬 NSTG 2022</span>
              <span className="badge-epfl">🌐 EPFL Global</span>
              ${corpusCount !== null &&
              html`<span className="ds-topbar-meta">${corpusCount.toLocaleString()} Guidelines</span>`}
            </div>
            <div className="ds-inline-form">
              <button className="ds-copy-btn" onClick=${() => setShowCmd(true)}>⌘K Search</button>
              <span className="ds-topbar-meta">FastMCP • 12 Tools</span>
            </div>
          </header>

          <main className="ds-main">
            ${tab === "consultation" &&
            html`<${ConsultationView}
              activeConvId=${activeConvId}
              onConversationChange=${selectConversation}
              onConversationsUpdated=${loadConversations}
            />`}
            ${tab === "qa" && html`<${MedicalQaView} />`}
            ${tab === "knowledge" && html`<${KnowledgeBaseView} />`}
            ${tab === "news" && html`<${MedicalNewsView} />`}
            ${tab === "calculators" && html`<${CalculatorsView} />`}
            ${tab === "telemetry" && html`<${TelemetryView} />`}
          </main>
        </div>

        ${showSettings &&
        html`<${LlmSettingsModal} onClose=${() => setShowSettings(false)} onSaved=${loadLlmInfo} />`}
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
