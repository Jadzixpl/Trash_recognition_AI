import { useEffect, useState, useRef } from "react";
import { useNavigate } from "react-router-dom";
import "./App.css";
import appleCore from "./assets/apple-core.png";
import battery from "./assets/battery.png";
import brokenGlass from "./assets/broken-glass.png";
import soda from "./assets/soda.png";
import paper from "./assets/paper.png";
import plasticBottle from "./assets/plastic-bottle.png";
import trash from "./assets/trash.png";
import logo from "./assets/eyeclassifytransp.svg";
const API_URL = "http://127.0.0.1:8000";
const WASTE_CLASSES = [
  {
    id: "plastic",
    name: "Plastik",
    icon: plasticBottle,
    color: "plastic"
  },
  {
    id: "glass",
    name: "Szkło",
    icon: brokenGlass,
    color: "glass"
  },
  {
    id: "paper",
    name: "Papier",
    icon: paper,
    color: "paper"
  },
  {
    id: "metal",
    name: "Metal",
    icon: soda,
    color: "metal"
  },
  {
    id: "bio",
    name: "Bio",
    icon: appleCore,
    color: "bio"
  },
  {
    id: "mixed",
    name: "Zmieszane",
    icon: trash,
    color: "mixed"
  },
  {
    id: "battery",
    name: "Bateria",
    icon: battery,
    color: "battery"
  }
];
function App() {
  const navigate = useNavigate();
  const [detections, setDetections] =
    useState([]);
  const [status, setStatus] =
    useState("idle");
  const [showCorrection, setShowCorrection] =
    useState(false);
  const [countdown, setCountdown] =
    useState(10);
    const [showIdleCountdown, setShowIdleCountdown] =
    useState(false);
  const [showAdminLogin, setShowAdminLogin] = useState(false);
  const [adminPassword, setAdminPassword] = useState("");
  const [adminError, setAdminError] = useState("");
const handleAdminLogin = () => {
    if (adminPassword.trim() === "admin123") {
      setShowAdminLogin(false);
      navigate("/admin");
    } else {
      setAdminError("Nieprawidłowe hasło.");
    }
  };
useEffect(() => {
  const handleKeyDown = (event) => {
    if (
      event.ctrlKey &&
      event.shiftKey &&
      event.code === "KeyQ"
    ) {
      event.preventDefault();
      setAdminPassword("");
      setAdminError("");
      setShowAdminLogin(true);
    }
  };
  window.addEventListener("keydown", handleKeyDown);
  return () => {
    window.removeEventListener("keydown", handleKeyDown);
  };
}, []);
const lastDetectionTime =
    useRef(null);
  useEffect(() => {
    const interval = setInterval(
      async () => {
        try {
          const response =
            await fetch(
              `${API_URL}/api/camera/detections`
            );
          const data =
            await response.json();
          const newDetections =
            data.detections || [];
          setDetections(
            newDetections
          );
          if (
            newDetections.length > 0
          ) {
            lastDetectionTime.current =
              Date.now();
            setCountdown(10);
            if (
              status === "idle"
            ) {
              setStatus(
                "active"
              );
            }
          }
        } catch (error) {
          console.error(
            "Błąd pobierania detekcji:",
            error
          );
        }
      },
      500
    );
    return () =>
      clearInterval(interval);
  }, [status]);
useEffect(() => {
  if (status !== "active") {
    return;
  }
  const timer = setInterval(() => {
    if (lastDetectionTime.current === null) {
      return;
    }
    const now = Date.now();
    const elapsed = Math.floor(
      (
        now -
        lastDetectionTime.current
      ) / 1000
    );
    if (elapsed < 10) {
      setCountdown(
        10 - elapsed
      );
      return;
    }
    const idleElapsed =
      elapsed - 10;
    const idleRemaining =
      Math.max(
        0,
        10 - idleElapsed
      );
    setCountdown(
      idleRemaining
    );
    setShowIdleCountdown(true);
    if (idleRemaining <= 0) {
      setShowIdleCountdown(false);
      setStatus("idle");
      setShowCorrection(false);
      setDetections([]);
      lastDetectionTime.current = null;
    }
  }, 250);
  return () =>
    clearInterval(timer);
}, [status]);
  const handleCorrection =
    async (selectedClass) => {
      setStatus(
        "capturing"
      );
      await new Promise(
        resolve =>
          setTimeout(
            resolve,
            1000
          )
      );
      try {
        const response =
          await fetch(
            `${API_URL}/api/camera/correct`,
            {
              method: "POST",
              headers: {
                "Content-Type":
                  "application/json"
              },
              body:
                JSON.stringify({
                  selected_class:
                    selectedClass
                })
            }
          );
        const data =
          await response.json();
        if (
          !data.success
        ) {
          throw new Error(
            data.message ||
            "Nie udało się zapisać."
          );
        }
        setShowCorrection(
          false
        );
        setStatus(
          "thanks"
        );
        setTimeout(
          () => {
            setStatus(
              "idle"
            );
            setDetections(
              []
            );
            lastDetectionTime.current =
              null;
          },
          2500
        );
      } catch (error) {
        console.error(
          "Błąd zapisu korekty:",
          error
        );
        setStatus(
          "error"
        );
      }
    };
  const handleConfirm =
    async () => {
      setStatus(
        "capturing"
      );
      await new Promise(
        resolve =>
          setTimeout(
            resolve,
            1000
          )
      );
      try {
        const response =
          await fetch(
            `${API_URL}/api/camera/confirm`,
            {
              method: "POST"
            }
          );
        const data =
          await response.json();
        if (
          !data.success
        ) {
          throw new Error(
            data.message ||
            "Nie udało się zapisać."
          );
        }
        setStatus(
          "thanks"
        );
        setTimeout(
          () => {
            setStatus(
              "idle"
            );
            setDetections(
              []
            );
            lastDetectionTime.current =
              null;
          },
          2500
        );
      } catch (error) {
        console.error(
          "Błąd potwierdzania:",
          error
        );
        setStatus(
          "error"
        );
      }
    };
  const handleUnsure = async () => {
  setStatus("capturing");
  await new Promise(
    resolve =>
      setTimeout(resolve, 1000)
  );
  try {
    const response = await fetch(
      `${API_URL}/api/camera/unsure`,
      {
        method: "POST"
      }
    );
    const data = await response.json();
    if (!data.success) {
      throw new Error(
        data.message ||
        "Nie udało się zapisać zdjęcia."
      );
    }
    setStatus("thanks");
    setTimeout(() => {
      setStatus("active");
    }, 2500);
  } catch (error) {
    console.error(
      "Błąd zapisu zdjęcia:",
      error
    );
    setStatus("error");
  }
};
  return (
    <div className="app">
      <header className="header">
        <div className="header-left">
          <img src={logo} alt="Logo" className="header-logo" />
        </div>
        <h1>Eyeclassify</h1>
        <div className="header-right">
          <Clock />
        </div>
      </header>
      <main className="main-content">
        <section className="camera-section">
          {status === "idle" ? (
            <div className="idle-camera">
              <div className="idle-icon">
                ♻️
              </div>
              <h2>
                Oczekiwanie na odpad
              </h2>
              <p>
                Połóż odpad w wyznaczonym miejscu.
              </p>
            </div>
          ) : (
            <img
              className="camera"
              src={
                `${API_URL}/api/camera/stream`
              }
              alt="Podgląd kamery"
            />
          )}
        </section>
        <section className="right-panel">
          {status === "idle" && (
            <div className="welcome-panel">
              <h2>
                Cześć! 👋
              </h2>
              <h2>
                Jestem Eyeclassify
              </h2>
              <p>
                Postaw swój odpad
                w otworze obok.
              </p>
              <p>
                Rozpoznam materiał
                i pomogę Ci określić,
                do której frakcji
                powinien trafić.
              </p>
            </div>
          )}
          {status === "active" && (
            <>
              <div className="detections-section">
                <h2>
                  Wykryte materiały
                </h2>
               <div className="detections">
                  {detections.map((detection, index) => {
                    const rawClassString = String(detection.class).toLowerCase();
                    const matchedClass = WASTE_CLASSES.find(w => rawClassString.includes(w.id));
                    const displayName = matchedClass ? matchedClass.name : detection.class;
                    return (
                      <div className="detection-card" key={index}>
                        <span style={{ fontSize: "1.2rem", fontWeight: "bold" }}>
                          {displayName}
                        </span>
                        <strong>
                          {(detection.confidence * 100).toFixed(1)}%
                        </strong>
                      </div>
                    );
                  })}
                </div>
              </div>
              {status === "active" && detections.length > 1 && (
                <div className="status-overlay multi-waste-overlay">
                  <div className="status-card multi-waste-card">
                    <div className="status-icon">
                      ⚠️
                    </div>
                    <h2>
                      Wykryto kilka odpadów
                    </h2>
                    <p>
                      Proszę oddzielić odpady i umieścić je pojedynczo.
                    </p>
                    <p>
                      Jeśli nie można ich rozdzielić, wyrzuć je do
                      <strong> odpadów zmieszanych.</strong>
                    </p>
                  </div>
                </div>
              )}
              {!showCorrection ? (
                <div className="correction-section">
                  <h2>
                    Czy wynik jest poprawny?
                  </h2>
                  <div className="confirmation-buttons">
                    <button
                      className="correct-button"
                      onClick={
                        handleConfirm
                      }
                    >
                      ✓ Tak, poprawnie
                    </button>
                    <button
                      className="correction-button"
                      onClick={() =>
                        setShowCorrection(
                          true
                        )
                      }
                    >
                      ✏️ Popraw klasyfikację
                    </button>
                      <button
                        className="unsure-button"
                        onClick={handleUnsure}
                      >
                        Nie jestem pewien
                      </button>
                  </div>
                </div>
              ) : (
                <div className="correction-section">
                  <h2>
                    Wybierz właściwą frakcję
                  </h2>
                  <p>
                    Pozostaw odpad na miejscu.
                  </p>
                  <div className="waste-grid">
                    {WASTE_CLASSES.map(
                      waste => (
                        <button
                          key={waste.id}
                          className={
                            `waste-button ${waste.color}`
                          }
                          onClick={() =>
                            handleCorrection(
                              waste.id
                            )
                          }
                        >
                          <img
                            className="waste-icon"
                            src={waste.icon}
                            alt={waste.name}
                          />
                          <span
                            className="waste-name"
                          >
                            {waste.name}
                          </span>
                        </button>
                      )
                    )}
                  </div>
                  <button
                    className="cancel-correction-button"
                    onClick={() =>
                      setShowCorrection(
                        false
                      )
                    }
                  >
                    ← Anuluj
                  </button>
                </div>
              )}
            </>
          )}
        </section>
      </main>
      {status === "capturing" && (
      <div className="status-overlay">
        <div className="status-card">
          <div className="status-icon">
            📸
          </div>
          <h2>
            Pozostaw odpad na miejscu
          </h2>
          <p>
            Za chwilę wykonamy zdjęcie.
          </p>
        </div>
      </div>
    )}
    {status === "thanks" && (
      <div className="status-overlay">
        <div className="status-card">
          <div className="status-icon">
            ✅
          </div>
          <h2>
            Dziękujemy!
          </h2>
          <p>
            Pomagasz ulepszać WasteVisionAI.
          </p>
        </div>
      </div>
    )}
    {showIdleCountdown && (
  <div className="status-overlay">
    <button
      className="status-card idle-countdown-card"
      onClick={() => {
        setShowIdleCountdown(false);
        setCountdown(10);
        lastDetectionTime.current = Date.now();
      }}
    >
      <div className="status-icon">
        ⏳
      </div>
      <h2>
        Czy nadal tutaj jesteś?
      </h2>
      <p>
        Brak aktywności użytkownika.
      </p>
      <div className="idle-countdown-number">
        {countdown}
      </div>
      <span className="idle-countdown-hint">
        Kliknij, aby kontynuować
      </span>
    </button>
  </div>
)}
{showAdminLogin && (
  <div className="status-overlay admin-overlay">
    <div className="status-card admin-login-card">
      <div className="status-icon">
        🔐
      </div>
      <h2>
        Panel administratora
      </h2>
      <p>
        Wprowadź hasło administratora.
      </p>
      <input
        id="adminPassword"
        name="adminPassword"
        type="password"
        autoComplete="current-password"
        value={adminPassword}
        onChange={(event) => {
          setAdminPassword(event.target.value);
          setAdminError("");
        }}
        placeholder="Hasło"
        autoFocus
        onKeyDown={(event) => {
          if (event.key === "Enter") {
            handleAdminLogin();
          }
        }}
      />
      {adminError && (
        <div className="admin-error">
          {adminError}
        </div>
      )}
      <div className="admin-login-buttons">
        <button
          onClick={() => setShowAdminLogin(false)}
        >
          Anuluj
        </button>
        <button
          onClick={handleAdminLogin}
        >
          Zaloguj
        </button>
      </div>
    </div>
  </div>
)}
    {status === "error" && (
      <div className="status-overlay">
        <div className="status-card error-card">
          <div className="status-icon">
            ⚠️
          </div>
          <h2>
            Coś poszło nie tak
          </h2>
          <p>
            Nie udało się zapisać zdjęcia.
          </p>
          <button
            onClick={() =>
              setStatus("active")
            }
          >
            Spróbuj ponownie
          </button>
        </div>
      </div>
    )}
    </div>
  );
}
function Clock() {
  const [time, setTime] =
    useState(
      new Date()
    );
  useEffect(() => {
    const interval =
      setInterval(
        () => {
          setTime(
            new Date()
          );
        },
        1000
      );
    return () =>
      clearInterval(
        interval
      );
  }, []);
  return (
    <div className="clock">
      {time.toLocaleTimeString(
        "pl-PL",
        {
          hour:
            "2-digit",
          minute:
            "2-digit",
          second:
            "2-digit"
        }
      )}
    </div>
  );
}
export default App;
