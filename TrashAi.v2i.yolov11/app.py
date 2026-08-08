import streamlit as st
from ultralytics import YOLO
from PIL import Image

MODEL_PATH = r"C:\Users\Jadzia\Documents\GitHub\Trash_recognition_AI\TrashAi.v2i.yolov11\runs\detect\runs\waste\yolo11m_version_1_1910\weights\best.pt"

CONFIDENCE = 0.50

@st.cache_resource
def load_model():
    return YOLO(MODEL_PATH)

model = load_model()


st.title("♻️ TrashAI")

st.write(
    "Wgraj zdjęcie odpadu, a model YOLO spróbuje określić jego klasę."
)

uploaded_file = st.file_uploader(
    "Wybierz zdjęcie",
    type=["jpg", "jpeg", "png"]
)


if uploaded_file is not None:

    image = Image.open(uploaded_file)

    st.subheader("Oryginalne zdjęcie")

    st.image(
        image,
        use_container_width=True
    )

    if st.button("🔍 Rozpoznaj odpad"):

        with st.spinner("Model analizuje zdjęcie..."):

            results = model.predict(
                source=image,
                conf=CONFIDENCE,
                imgsz=640,
                device=0
            )

        result = results[0]

        annotated_image = result.plot()

        annotated_image = annotated_image[:, :, ::-1]

        st.subheader("Wynik")

        st.image(
            annotated_image,
            use_container_width=True
        )

        boxes = result.boxes

        if len(boxes) == 0:

            st.warning(
                "Nie udało się wykryć żadnego odpadu."
            )

        else:

            st.subheader("Wykryte obiekty")

            for box in boxes:

                class_id = int(box.cls[0])
                confidence = float(box.conf[0])

                class_name = result.names[class_id]

                st.write(
                    f"**{class_name}** — "
                    f"{confidence * 100:.1f}%"
                )