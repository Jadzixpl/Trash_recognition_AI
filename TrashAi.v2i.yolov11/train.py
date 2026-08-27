from ultralytics import YOLO


def main():
    # Model bazowy
    model = YOLO("yolo11s.pt")

    # Trening
    results = model.train(
        data="data.yaml",

        epochs=200,
        imgsz=704,
        batch=8,
        workers=4,

        # augmentacja
        
        degrees=10,
        translate=0.1,
        scale=0.3,
        fliplr=0.5,

        # zapisywanie
        project="runs/waste",
        name="yolo11s_version_3_6000",

        # zatrzymanie, jeśli model przestaje się poprawiać
        patience=20,

        # wykorzystanie GPU, jeśli jest dostępne
        device=0,
    )


if __name__ == "__main__":
    main()