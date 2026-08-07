from ultralytics import YOLO


def main():
    # Model bazowy
    model = YOLO("yolo11m.pt")

    # Trening
    results = model.train(
        data="data.yaml",

        epochs=100,
        imgsz=640,
        batch=8,

        # augmentacja
        degrees=10,
        translate=0.1,
        scale=0.5,
        fliplr=0.5,

        # zapisywanie
        project="runs/waste",
        name="yolo11m_version_1_1910",

        # zatrzymanie, jeśli model przestaje się poprawiać
        patience=10,

        # wykorzystanie GPU, jeśli jest dostępne
        device=0,
    )


if __name__ == "__main__":
    main()