import { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell } from "recharts";
import "./App.css";
import "./AdminPanel.css";
const API_URL = `http://${window.location.hostname}:8000`;const MONTHS = [
  { value: "ALL", label: "Cały rok"},
  { value: "01", label: "Styczeń" },
  { value: "02", label: "Luty" },
  { value: "03", label: "Marzec" },
  { value: "04", label: "Kwiecień" },
  { value: "05", label: "Maj" },
  { value: "06", label: "Czerwiec" },
  { value: "07", label: "Lipiec" },
  { value: "08", label: "Sierpień" },
  { value: "09", label: "Wrzesień" },
  { value: "10", label: "Październik" },
  { value: "11", label: "Listopad" },
  { value: "12", label: "Grudzień" }
];
const CLASS_NAMES_MAP = {
  "plastic": "Plastik", "glass": "Szkło", "paper": "Papier", "metal": "Metal",
  "bio": "Bio", "mixed": "Zmieszane", "battery": "Bateria"
};
function AdminPanel() {
  const navigate = useNavigate();
  const [currentView, setCurrentView] = useState("dashboard");
  const [systemData, setSystemData] = useState(null);
  const [loadingInitial, setLoadingInitial] = useState(true);
  const today = new Date();
  const [selectedYear, setSelectedYear] = useState(today.getFullYear().toString());
  const [selectedMonth, setSelectedMonth] = useState(String(today.getMonth() + 1).padStart(2, '0'));
  const [statsData, setStatsData] = useState([]);
  const [loadedStatsQuery, setLoadedStatsQuery] = useState(null);
  const [feedbackItems, setFeedbackItems] = useState([]);
  const [loadingFeedback, setLoadingFeedback] = useState(false);
  const [exporting, setExporting] = useState(false);
  const [feedbackFilter, setFeedbackFilter] = useState("all");
  const [powerSettings, setPowerSettings] = useState({ sleep_time: "23:00", wake_time: "06:00" });
  const [localModels, setLocalModels] = useState([]);
  const [activeModelName, setActiveModelName] = useState("Brak");
  const [usbModels, setUsbModels] = useState([]);
  const [scanningUsb, setScanningUsb] = useState(false);
  const [isImporting, setIsImporting] = useState(false);
  const [downloadingZip, setDownloadingZip] = useState(false);
  const [uploadingModel, setUploadingModel] = useState(false);
  useEffect(() => {
    fetch(`${API_URL}/api/admin`)
      .then(res => res.json())
      .then(data => setSystemData(data))
      .catch(console.error)
      .finally(() => setLoadingInitial(false));
  }, []);
  useEffect(() => {
    if (currentView !== "stats") return;
    const queryParam = selectedMonth === "ALL" ? selectedYear : `${selectedYear}-${selectedMonth}`;
    let cancelled = false;
    fetch(`${API_URL}/api/stats?month=${queryParam}`)
      .then(res => res.json())
      .then(data => {
        if (!cancelled) setStatsData(data);
      })
      .catch(() => {
        if (!cancelled) setStatsData([]);
      })
      .finally(() => {
        if (!cancelled) setLoadedStatsQuery(queryParam);
      });
    return () => { cancelled = true; };
  }, [currentView, selectedMonth, selectedYear]);
  useEffect(() => {
    if (currentView !== "feedback") return;
    fetch(`${API_URL}/api/feedback`)
      .then(res => res.json())
      .then(data => setFeedbackItems(data))
      .catch(() => setFeedbackItems([]))
      .finally(() => setLoadingFeedback(false));
  }, [currentView]);
  useEffect(() => {
    if (currentView !== "settings") return;
    fetch(`${API_URL}/api/settings/power`)
      .then(res => res.json())
      .then(data => setPowerSettings(data))
      .catch(console.error);
  }, [currentView]);
  const fetchLocalModels = useCallback(async () => {
    try {
      const res = await fetch(`${API_URL}/api/models/local`);
      return await res.json();
    } catch {
      console.error("Brak połączenia z API Modeli");
      return null;
    }
  }, []);
  useEffect(() => {
    if (currentView === "model") {
      fetchLocalModels().then(data => {
        if (!data) return;
        setLocalModels(data.models || []);
        setActiveModelName(data.active || "Brak");
        setSystemData(current => current ? {...current, model: data.active} : current);
      });
    }
  }, [currentView, fetchLocalModels]);
  const handleScanUSB = async () => {
    setScanningUsb(true);
    setUsbModels([]);
    try {
      const res = await fetch(`${API_URL}/api/models/usb`);
      const data = await res.json();
      if (data.success) {
        setUsbModels(data.models);
        if (data.models.length === 0) alert("Brak plików .pt na podpiętym pendrivie.");
      } else {
        alert(`Błąd: ${data.message}`);
      }
    } catch { alert("Brak odpowiedzi od backendu. Podpięto pendrive?"); }
    finally { setScanningUsb(false); }
  };
  const handleImportModel = async (modelObj) => {
    setIsImporting(true);
    try {
      const res = await fetch(`${API_URL}/api/models/import`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source_path: modelObj.path, filename: modelObj.filename })
      });
      const data = await res.json();
      if (data.success) {
        alert(data.message);
        fetchLocalModels();
      } else {
        alert(`Błąd importu: ${data.message}`);
      }
    } catch { alert("Błąd sieciowy."); }
    finally { setIsImporting(false); }
  };
  const handleSetActiveModel = async (filename) => {
    try {
      const res = await fetch(`${API_URL}/api/models/active`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ filename })
      });
      const data = await res.json();
      if (data.success) {
        alert(`Sukces: ${data.message}`);
        fetchLocalModels();
      } else {
        alert(`Błąd: ${data.message}`);
      }
    } catch { alert("Błąd komunikacji."); }
  };
  const handleExportUSB = async () => {
    setExporting(true);
    try {
      const response = await fetch(`${API_URL}/api/feedback/export/usb`, { method: "POST" });
      const data = await response.json();
      if (data.success) alert(`Zgrywanie zakończone!\n\n${data.message}`);
      else alert(`Błąd zgrywania:\n\n${data.message}`);
    } catch { alert("Błąd połączenia z serwerem."); }
    finally { setExporting(false); }
  };
  const handleDownloadZip = async () => {
    setDownloadingZip(true);
    try {
      const response = await fetch(`${API_URL}/api/feedback/download`);
      if (!response.ok) {
        const errData = await response.json().catch(() => ({}));
        alert(`⚠️ ${errData.detail || "Nie udało się pobrać archiwum ZIP."}`);
        return;
      }

      const blob = await response.blob();
      const url = window.URL.createObjectURL(blob);

      // Odczyt nazwy pliku z nagłówka serwera lub użycie domyślnej
      const disposition = response.headers.get("Content-Disposition");
      let filename = "waste_dataset.zip";
      if (disposition && disposition.includes("filename=")) {
        filename = disposition.split("filename=")[1].replace(/["']/g, "").trim();
      }

      const link = document.createElement("a");
      link.href = url;
      link.setAttribute("download", filename);
      document.body.appendChild(link);
      link.click();
      link.remove();
      window.URL.revokeObjectURL(url);
    } catch {
      alert("Błąd połączenia z serwerem podczas pobierania ZIP.");
    } finally {
      setDownloadingZip(false);
    }
  };

  const handleUploadModelFile = async (event) => {
    const file = event.target.files?.[0];
    if (!file) return;

    setUploadingModel(true);
    const formData = new FormData();
    formData.append("file", file);

    try {
      const response = await fetch(`${API_URL}/api/models/upload`, {
        method: "POST",
        body: formData
      });
      const data = await response.json();

      if (data.success) {
        alert(`✅ ${data.message}`);
        fetchLocalModels();
      } else {
        alert(`⚠️ ${data.message}`);
      }
    } catch {
      alert("Błąd połączenia podczas przesyłania pliku modelu.");
    } finally {
      setUploadingModel(false);
      event.target.value = ""; // Reset inputu, aby można było wgrać ten sam plik ponownie
    }
  };
  const handleClearFeedback = async () => {
    if (!window.confirm("UWAGA: Ta operacja nieodwracalnie usunie wszystkie zdjęcia z bazy! Kontynuować?")) return;
    try {
      const res = await fetch(`${API_URL}/api/feedback`, { method: "DELETE" });
      const data = await res.json();
      if (data.success) {
        alert("Baza wyczyszczona pomyślnie.");
        setFeedbackItems([]);
      }
    } catch { alert("Błąd usuwania plików."); }
  };
  const handleSavePowerSettings = async () => {
    try {
      const res = await fetch(`${API_URL}/api/settings/power`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(powerSettings)
      });
      if (res.ok) alert("Harmonogram zasilania zapisany!");
    } catch { alert("Błąd zapisu na dysku (Power)."); }
  };
  const renderDashboard = () => (
    <>
      <div className="admin-cards">
        <div className="admin-card"><span className="admin-card-icon">🤖</span><span className="admin-card-label">Model</span><strong>{systemData?.model || "Brak danych"}</strong></div>
        <div className="admin-card"><span className="admin-card-icon">🟢</span><span className="admin-card-label">Status</span><strong>{systemData?.status || "Brak danych"}</strong></div>
        <div className="admin-card"><span className="admin-card-icon">♻️</span><span className="admin-card-label">System</span><strong>{systemData?.system || "Brak danych"}</strong></div>
      </div>
      <div className="admin-sections">
        <button type="button" className="admin-section-card" onClick={() => setCurrentView("stats")}>
          <span>📊</span><div><h2>Statystyki</h2><p>Statystyki wykrywania odpadów</p></div>
        </button>
        <button type="button" className="admin-section-card" onClick={() => { setLoadingFeedback(true); setCurrentView("feedback"); }}>
          <span>🗂️</span><div><h2>Feedback</h2><p>Zdjęcia i korekty użytkowników</p></div>
        </button>
        <button type="button" className="admin-section-card" onClick={() => setCurrentView("model")}>
          <span>🧠</span><div><h2>Model AI</h2><p>Zaktualizuj wagi sieci z USB</p></div>
        </button>
        <button type="button" className="admin-section-card" onClick={() => setCurrentView("settings")}>
          <span>⚙️</span><div><h2>Ustawienia</h2><p>Zarządzanie zasilaniem (RTC)</p></div>
        </button>
      </div>
    </>
  );
  const renderStats = () => {
    const totalWaste = statsData.reduce((sum, item) => sum + (item.amount || 0), 0);
    const queryParam = selectedMonth === "ALL" ? selectedYear : `${selectedYear}-${selectedMonth}`;
    const loadingStats = loadedStatsQuery !== queryParam;
    return (
      <div className="stats-container">
        <div className="stats-header" style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px' }}>
          <h2>Ilość zidentyfikowanych odpadów</h2>
          <div style={{ display: 'flex', gap: '10px' }}>
            <select value={selectedMonth} onChange={(e) => setSelectedMonth(e.target.value)} style={{ padding: '8px', borderRadius: '8px' }}>
              {MONTHS.map(m => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
            <select value={selectedYear} onChange={(e) => setSelectedYear(e.target.value)} style={{ padding: '8px', borderRadius: '8px' }}>
              <option value="2027">2027</option><option value="2026">2026</option><option value="2025">2025</option>
            </select>
          </div>
        </div>
        <div style={{ width: '100%', height: 600, backgroundColor: 'white', padding: '30px', borderRadius: '18px', boxShadow: '0 4px 6px rgba(0,0,0,0.1)' }}>
          {loadingStats ? <div style={{ display: 'flex', height: '100%', alignItems: 'center', justifyContent: 'center' }}>Pobieranie statystyk...</div> : totalWaste === 0 ? <div style={{ display: 'flex', flexDirection: 'column', height: '100%', alignItems: 'center', justifyContent: 'center', color: '#6b7280' }}><span style={{ fontSize: '2rem', marginBottom: '10px' }}>📭</span><span>Brak zarejestrowanych odpadów.</span></div> : (
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={statsData} margin={{ top: 20, right: 30, left: 0, bottom: 5 }}>
                <CartesianGrid stroke="#e5e7eb" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="name" axisLine={false} tickLine={false} tick={{ fill: '#4b5563', fontSize: 18 }} />
                <YAxis axisLine={false} tickLine={false} tick={{ fill: '#4b5563', fontSize: 18 }} />
                <Tooltip cursor={{ fill: 'rgba(0,0,0,0.05)' }} contentStyle={{ borderRadius: '8px', border: 'none', boxShadow: '0 4px 6px rgba(0,0,0,0.1)' }} />
                <Bar dataKey="amount" radius={[6, 6, 0, 0]}>
                  {statsData.map((entry, index) => <Cell key={`cell-${index}`} fill={entry.color} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          )}
        </div>
      </div>
    );
  };
  const renderFeedback = () => {
    const filteredFeedback = feedbackFilter === "all" ? feedbackItems : feedbackItems.filter(item => item.type === feedbackFilter);
    return (
      <div className="feedback-container">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '20px', flexWrap: 'wrap', gap: '15px' }}>
          <h2>Baza wiedzy z kamer (Feedback)</h2>
          <div style={{ display: 'flex', gap: '10px', alignItems: 'center' }}>
            <button type="button" onClick={() => setFeedbackFilter("all")} style={{ padding: '8px 16px', borderRadius: '8px', cursor: 'pointer', border: '1px solid #ccc', backgroundColor: feedbackFilter === "all" ? '#e5e7eb' : 'white', fontWeight: feedbackFilter === "all" ? 'bold' : 'normal' }}>Wszystkie</button>
            <button type="button" onClick={() => setFeedbackFilter("confirmed")} style={{ padding: '8px 16px', borderRadius: '8px', cursor: 'pointer', border: '1px solid #dcfce7', backgroundColor: feedbackFilter === "confirmed" ? '#dcfce7' : 'white', color: '#166534' }}>Potwierdzone</button>
            <button type="button" onClick={() => setFeedbackFilter("corrected")} style={{ padding: '8px 16px', borderRadius: '8px', cursor: 'pointer', border: '1px solid #fee2e2', backgroundColor: feedbackFilter === "corrected" ? '#fee2e2' : 'white', color: '#991b1b' }}>Poprawione</button>
            <button type="button" onClick={() => setFeedbackFilter("unsure")} style={{ padding: '8px 16px', borderRadius: '8px', cursor: 'pointer', border: '1px solid #fef08a', backgroundColor: feedbackFilter === "unsure" ? '#fef08a' : 'white', color: '#854d0e' }}>Niepewne</button>
            <button type="button" onClick={handleExportUSB} disabled={exporting} style={{ padding: '8px 16px', borderRadius: '8px', cursor: exporting ? 'wait' : 'pointer', border: 'none', backgroundColor: exporting ? '#93c5fd' : '#3b82f6', color: 'white', fontWeight: 'bold', marginLeft: '10px' }}>
              {exporting ? '⏳ Pakowanie...' : '💾 Zgraj dataset na USB'}
            </button>
            <button
            type="button"
            onClick={handleDownloadZip}
            disabled={downloadingZip}
            style={{
              padding: '8px 16px',
              borderRadius: '8px',
              cursor: downloadingZip ? 'wait' : 'pointer',
              border: 'none',
              backgroundColor: downloadingZip ? '#6ee7b7' : '#10b981',
              color: 'white',
              fontWeight: 'bold',
              marginLeft: '10px'
            }}
          >
            {downloadingZip ? '⏳ Pobieranie...' : '🌐 Pobierz ZIP'}
          </button>

          <button
            type="button"
            onClick={handleExportUSB}
            disabled={exporting}
            style={{
              padding: '8px 16px',
              borderRadius: '8px',
              cursor: exporting ? 'wait' : 'pointer',
              border: 'none',
              backgroundColor: exporting ? '#93c5fd' : '#3b82f6',
              color: 'white',
              fontWeight: 'bold'
            }}
          >
            {exporting ? '⏳ Pakowanie...' : '💾 Zgraj na USB'}
          </button>
            <button type="button" onClick={handleClearFeedback} style={{ padding: '8px 16px', borderRadius: '8px', cursor: 'pointer', border: 'none', backgroundColor: '#ef4444', color: 'white', fontWeight: 'bold' }}>🗑️ Wyczyść</button>
          </div>
        </div>
        {loadingFeedback ? <p>Ładowanie zdjęć z serwera...</p> : filteredFeedback.length === 0 ? <div style={{ padding: '40px', textAlign: 'center', backgroundColor: 'white', borderRadius: '12px', color: '#6b7280' }}>📭 Brak zdjęć dla wybranego filtru.</div> : (
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(375px, 1fr))", gap: "30px" }}>
            {filteredFeedback.map((item) => {
              const displayName = CLASS_NAMES_MAP[item.metadata.selected_class] || item.metadata.selected_class;
              return (
                <div key={item.id} style={{ backgroundColor: "#fff", borderRadius: "18px", overflow: "hidden", boxShadow: "0 4px 6px rgba(0,0,0,0.1)" }}>
                  <img src={`${API_URL}${item.image_url}`} alt={item.id} style={{ width: "100%", height: "300px", objectFit: "cover", display: "block" }} />
                  <div style={{ padding: "22px" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "15px" }}>
                      <strong style={{ fontSize: "1.65rem" }}>{displayName}</strong>
                      <span style={{ padding: "6px 12px", borderRadius: "9px", fontSize: "1.5rem", fontWeight: "bold", backgroundColor: item.type === "confirmed" ? "#dcfce7" : item.type === "corrected" ? "#fee2e2" : "#fef08a", color: item.type === "confirmed" ? "#166534" : item.type === "corrected" ? "#991b1b" : "#854d0e" }}>
                        {item.type === "confirmed" ? "Potwierdzone" : item.type === "corrected" ? "Poprawione" : "Niepewne"}
                      </span>
                    </div>
                    <p style={{ margin: "0", fontSize: "1.5rem", color: "#6b7280" }}>Data: {item.metadata.timestamp.replace(/(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})/, "$1-$2-$3 $4:$5:$6")}</p>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    );
  };
  const renderSettings = () => (
    <div className="admin-settings-card">
      <h2>🔋 Zarządzanie energią (Smart Power)</h2>
      <p className="admin-settings-description">
        Aby zminimalizować zużycie energii, system przejdzie w tryb uśpienia o wyznaczonej godzinie (Suspend to RAM). Rano obudzi się automatycznie.
      </p>
      <div className="admin-settings-fields">
        <div className="admin-settings-field">
          <label>😴 Godzina uśpienia:</label>
          <input type="time" value={powerSettings.sleep_time} onChange={(e) => setPowerSettings({...powerSettings, sleep_time: e.target.value})} />
        </div>
        <div className="admin-settings-field">
          <label>🌅 Godzina wybudzenia:</label>
          <input type="time" value={powerSettings.wake_time} onChange={(e) => setPowerSettings({...powerSettings, wake_time: e.target.value})} />
        </div>
      </div>
      <button type="button" className="admin-settings-save" onClick={handleSavePowerSettings}>
        💾 Zapisz harmonogram
      </button>
    </div>
  );
const renderModelAI = () => (
    <div style={{ display: "flex", gap: "30px", flexWrap: "wrap" }}>
      <div style={{ flex: "1", minWidth: "300px", padding: "30px", backgroundColor: "white", borderRadius: "12px", boxShadow: "0 4px 6px rgba(0,0,0,0.1)" }}>
        <h2 style={{ marginBottom: "20px" }}>Wewnętrzna baza modeli</h2>
        <div style={{ marginBottom: "20px", padding: "15px", backgroundColor: "#f3f4f6", borderRadius: "8px", borderLeft: "4px solid #3b82f6" }}>
          <span style={{ color: "#6b7280", fontSize: "1.5rem" }}>Aktywny model w pamięci RAM:</span>
          <div style={{ fontSize: "1.95rem", fontWeight: "bold", marginTop: "8px", color: "#111827" }}>
            🧠 {activeModelName}
          </div>
        </div>
        {localModels.length === 0 ? (
          <p style={{ color: "#6b7280" }}>Brak modeli na dysku. Wgraj plik z komputera lub zaimportuj z Pendrive'a.</p>
        ) : (
          <ul style={{ listStyleType: "none", padding: 0 }}>
            {localModels.map(model => (
              <li key={model} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "12px", borderBottom: "1px solid #e5e7eb" }}>
                <strong>{model}</strong>
                {model !== activeModelName ? (
                  <button type="button" onClick={() => handleSetActiveModel(model)} style={{ padding: "6px 12px", backgroundColor: "#3b82f6", color: "white", border: "none", borderRadius: "6px", cursor: "pointer", fontWeight: "bold" }}>
                    Aktywuj
                  </button>
                ) : (
                  <span style={{ color: "#10b981", fontWeight: "bold" }}>✓ W użyciu</span>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      <div style={{ flex: "1", minWidth: "300px", padding: "30px", backgroundColor: "white", borderRadius: "12px", boxShadow: "0 4px 6px rgba(0,0,0,0.1)" }}>
        <h2 style={{ marginBottom: "10px" }}>Aktualizacja OTA / Z pendrive'a</h2>
        <p style={{ color: "#6b7280", marginBottom: "20px" }}>
          Wgraj plik wyuczonych wag sieci <strong>(.pt)</strong> zdalnie z komputera lub skopiuj go z podpiętego pendrive'a.
        </p>
        <label
          style={{
            display: "block",
            width: "100%",
            padding: "12px",
            backgroundColor: uploadingModel ? "#d1d5db" : "#3b82f6",
            color: "white",
            fontWeight: "bold",
            borderRadius: "8px",
            cursor: uploadingModel ? "wait" : "pointer",
            fontSize: "1.1rem",
            textAlign: "center",
            marginBottom: "12px",
            boxSizing: "border-box"
          }}
        >
          {uploadingModel ? "⏳ Wysyłanie pliku..." : "🌐 Wybierz plik .pt z dysku"}
          <input
            type="file"
            accept=".pt"
            onChange={handleUploadModelFile}
            disabled={uploadingModel || isImporting}
            style={{ display: "none" }}
          />
        </label>
        <button
          type="button"
          onClick={handleScanUSB}
          disabled={scanningUsb || isImporting || uploadingModel}
          style={{ width: "100%", padding: "12px", backgroundColor: scanningUsb ? "#d1d5db" : "#10b981", color: "white", fontWeight: "bold", border: "none", borderRadius: "8px", cursor: scanningUsb ? "wait" : "pointer", fontSize: "1.1rem", marginBottom: "20px" }}
        >
          {scanningUsb ? "🔍 Przeszukiwanie USB..." : "🔍 Skanuj Pendrive'a"}
        </button>
        {usbModels.length > 0 && (
          <ul style={{ listStyleType: "none", padding: 0 }}>
            {usbModels.map(model => (
              <li key={model.path} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "12px", border: "1px solid #e5e7eb", borderRadius: "8px", marginBottom: "10px" }}>
                <span style={{ wordBreak: "break-all" }}>{model.filename}</span>
                <button
                  type="button"
                  onClick={() => handleImportModel(model)}
                  disabled={isImporting || uploadingModel}
                  style={{ marginLeft: "15px", padding: "6px 12px", backgroundColor: isImporting ? "#d1d5db" : "#f59e0b", color: "white", border: "none", borderRadius: "6px", cursor: isImporting ? "wait" : "pointer", fontWeight: "bold", whiteSpace: "nowrap" }}
                >
                  ⬇️ Importuj
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
  return (
    <div className="admin-page">
      <header className="admin-header">
        <div className="admin-logo">WasteVisionAI</div>
        <div className="admin-title">Panel administratora</div>
        <button type="button" className="admin-back-button" onClick={() => currentView !== "dashboard" ? setCurrentView("dashboard") : navigate("/")}>← Powrót</button>
      </header>
      <main className={`admin-content${currentView === "settings" ? " admin-settings-view" : ""}`}>
        <h1>
          {currentView === "dashboard" && "Panel administratora"}
          {currentView === "stats" && "Statystyki systemu"}
          {currentView === "feedback" && "Audyt i zgłoszenia użytkowników"}
          {currentView === "model" && "Zarządzanie siecią neuronową (Edge AI)"}
          {currentView === "settings" && "Konfiguracja Systemu"}
        </h1>
        <p className="admin-subtitle">
          {currentView === "dashboard" && "Zarządzanie systemem WasteVisionAI"}
          {currentView === "stats" && "Raporty frakcji odpadów z bazy SQLite"}
          {currentView === "feedback" && "Zarządzanie zebranym datasetem"}
          {currentView === "model" && "Wgrywaj i przełączaj nowe wagi dla modelu YOLO"}
          {currentView === "settings" && "Sterowanie węzłem brzegowym (Edge Node)"}
        </p>
        {loadingInitial ? (
          <div className="admin-loading">Ładowanie danych poczatkowych...</div>
        ) : (
          <div className={`admin-view-content${currentView === "settings" ? " admin-settings-content" : ""}`}>
            {currentView === "dashboard" && renderDashboard()}
            {currentView === "stats" && renderStats()}
            {currentView === "feedback" && renderFeedback()}
            {currentView === "model" && renderModelAI()}
            {currentView === "settings" && renderSettings()}
          </div>
        )}
      </main>
    </div>
  );
}
export default AdminPanel;
