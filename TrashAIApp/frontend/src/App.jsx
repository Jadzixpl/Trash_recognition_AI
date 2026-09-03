import { useEffect, useState } from "react";

import "./App.css";


function App() {

  const [detections, setDetections] = useState([]);


  // =========================
  // POBIERANIE DETEKCJI
  // =========================

  useEffect(() => {

    const interval = setInterval(async () => {

      try {

        const response = await fetch(
          "http://127.0.0.1:8000/api/camera/detections"
        );

        const data = await response.json();

        setDetections(
          data.detections
        );

      } catch (error) {

        console.error(
          "Błąd pobierania detekcji:",
          error
        );

      }

    }, 300);


    return () => {

      clearInterval(interval);

    };

  }, []);


  // =========================
  // UI
  // =========================

  return (

    <div className="app">

      <header className="header">

        <h1>
          TrashAI ♻️
        </h1>

        <p>
          Inteligentne rozpoznawanie odpadów
        </p>

      </header>


      <main className="main">


        {/* =========================
            KAMERA
        ========================= */}

        <section className="camera-section">

          <img
            className="camera"
            src="http://127.0.0.1:8000/api/camera/stream"
            alt="Podgląd kamery"
          />

        </section>


        {/* =========================
            WYNIKI
        ========================= */}

        <section className="results">

          <h2>
            Wykryte materiały
          </h2>


          {detections.length === 0 && (

            <div className="empty">

              Oczekiwanie na odpad...

            </div>

          )}


          {detections.map(
            (detection, index) => (

              <div
                className="detection-card"
                key={index}
              >

                <div>

                  <strong>

                    {detection.class_name}

                  </strong>

                </div>


                <div>

                  Pewność:{" "}

                  {(
                    detection.confidence * 100
                  ).toFixed(1)}

                  %

                </div>

              </div>

            )
          )}

        </section>


      </main>

    </div>
  );
}


export default App;