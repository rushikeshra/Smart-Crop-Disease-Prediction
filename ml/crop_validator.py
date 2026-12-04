import os
import json
import time
import logging
import threading
import numpy as np
from PIL import Image

# Suppress verbose TensorFlow C++ info/warning logs before importing TensorFlow
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

import tensorflow as tf

tf.get_logger().setLevel("ERROR")

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
logger = logging.getLogger("smartcrop.ml")


def _configure_tensorflow_cpu():
    """Configure TensorFlow CPU thread pools to prevent thread contention on low-resource hosts."""
    try:
        intra = int(os.getenv("TF_INTRA_OP_THREADS", str(min(2, os.cpu_count() or 2))))
        inter = int(os.getenv("TF_INTER_OP_THREADS", "1"))
        tf.config.threading.set_intra_op_parallelism_threads(max(1, intra))
        tf.config.threading.set_inter_op_parallelism_threads(max(1, inter))
    except RuntimeError:
        # Threading settings can only be modified before TensorFlow runtime initialization
        pass


# Mapping from internal crop names to human-readable names and their supported disease classes
SUPPORTED_CROPS_INFO = {
    "Apple": {
        "display_name": "Apple",
        "scientific_name": "Malus domestica",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Apple___Apple_scab", "Apple___Black_rot", "Apple___healthy"],
        "diseases": ["Apple Scab", "Black Rot", "Healthy Foliage"]
    },
    "Bell_Pepper": {
        "display_name": "Bell Pepper (Capsicum)",
        "scientific_name": "Capsicum annuum",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Pepper__bell___Bacterial_spot", "Pepper__bell___healthy"],
        "diseases": ["Bacterial Spot", "Healthy Foliage"]
    },
    "Corn": {
        "display_name": "Corn (Maize)",
        "scientific_name": "Zea mays",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Corn_(maize)___Common_rust_", "Corn_(maize)___healthy"],
        "diseases": ["Common Rust", "Healthy Foliage"]
    },
    "Grape": {
        "display_name": "Grape",
        "scientific_name": "Vitis vinifera",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Grape___Black_rot", "Grape___healthy"],
        "diseases": ["Black Rot", "Healthy Foliage"]
    },
    "Potato": {
        "display_name": "Potato",
        "scientific_name": "Solanum tuberosum",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Potato___Early_blight", "Potato___Late_blight", "Potato___healthy"],
        "diseases": ["Early Blight", "Late Blight", "Healthy Foliage"]
    },
    "Tomato": {
        "display_name": "Tomato",
        "scientific_name": "Solanum lycopersicum",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": ["Tomato___Early_blight", "Tomato___Late_blight", "Tomato___healthy"],
        "diseases": ["Early Blight", "Late Blight", "Healthy Foliage"]
    },
    "Soybean": {
        "display_name": "Soybean",
        "scientific_name": "Glycine max",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": [
            "Soybean___Bacterial_blight",
            "Soybean___Frogeye_leaf_spot",
            "Soybean___Soybean_rust",
            "Soybean___healthy"
        ],
        "diseases": [
            "Bacterial Blight",
            "Frogeye Leaf Spot",
            "Soybean Rust",
            "Healthy Foliage"
        ]
    },
    "Green_Gram": {
        "display_name": "Green Gram (Vigna radiata)",
        "scientific_name": "Vigna radiata",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": [
            "Green_Gram___Cercospora_leaf_spot",
            "Green_Gram___Yellow_mosaic",
            "Green_Gram___Powdery_mildew",
            "Green_Gram___healthy"
        ],
        "diseases": [
            "Cercospora Leaf Spot",
            "Yellow Mosaic Virus",
            "Powdery Mildew",
            "Healthy Foliage"
        ]
    },
    "Cotton": {
        "display_name": "Cotton (Gossypium spp.)",
        "scientific_name": "Gossypium spp.",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": [
            "Cotton___Bacterial_blight",
            "Cotton___Leaf_curl_virus",
            "Cotton___Alternaria_leaf_spot",
            "Cotton___healthy"
        ],
        "diseases": [
            "Bacterial Blight",
            "Leaf Curl Virus",
            "Alternaria Leaf Spot",
            "Healthy Foliage"
        ]
    },
    "Pigeon_Pea": {
        "display_name": "Pigeon Pea / Red Gram (Cajanus cajan)",
        "scientific_name": "Cajanus cajan",
        "supports_disease": True,
        "model_trained": True,
        "disease_classes": [
            "Pigeon_Pea___Sterility_mosaic",
            "Pigeon_Pea___Phytophthora_blight",
            "Pigeon_Pea___Cercospora_leaf_spot",
            "Pigeon_Pea___healthy"
        ],
        "diseases": [
            "Sterility Mosaic",
            "Phytophthora Blight",
            "Cercospora Leaf Spot",
            "Healthy Foliage"
        ]
    }
}

_SUPPORTED_DISPLAY_CROPS = [
    info["display_name"] for info in SUPPORTED_CROPS_INFO.values() if info["supports_disease"]
]


class CropSystemValidator:
    _instance = None
    _instance_lock = threading.Lock()

    def __init__(self):
        self.crop_model = None
        self.crop_feat_extractor = None
        self.crop_dual_model = None
        self.crop_classes = None
        self.crop_centroids = None
        self._centroid_cache = {}
        self.disease_model = None
        self.disease_classes = None
        self.disease_info = None
        self._allowed_class_map = {}
        self._crop_infer = None
        self._disease_infer = None
        self.init_time_sec = 0.0
        self.load_models()

    @classmethod
    def get_instance(cls):
        if cls._instance is None:
            with cls._instance_lock:
                if cls._instance is None:
                    cls._instance = CropSystemValidator()
        return cls._instance

    def load_models(self):
        t_start = time.perf_counter()
        _configure_tensorflow_cpu()
        models_dir = os.path.join(BASE_DIR, "models")

        # 1. Load Crop Classifier (prefer .h5 first for fast, reliable Keras loading; fallback to .keras)
        crop_candidates = [
            os.path.join(models_dir, "crop_model_best.h5"),
            os.path.join(models_dir, "crop_model.keras"),
        ]
        for candidate_path in crop_candidates:
            if os.path.exists(candidate_path):
                try:
                    self.crop_model = tf.keras.models.load_model(candidate_path, compile=False)
                    # Build a single dual-output model sharing weights so embedding + logits run in 1 forward pass
                    try:
                        feat_output = self.crop_model.get_layer("crop_features").output
                        self.crop_dual_model = tf.keras.Model(
                            inputs=self.crop_model.input,
                            outputs=[feat_output, self.crop_model.output],
                        )
                        self.crop_feat_extractor = tf.keras.Model(
                            inputs=self.crop_model.input,
                            outputs=feat_output,
                        )
                    except Exception:
                        self.crop_dual_model = None
                        self.crop_feat_extractor = None
                    print(f"[ML SUCCESS] Crop Classifier model loaded from {os.path.basename(candidate_path)}.")
                    break
                except Exception as e:
                    print(f"[ML WARNING] Could not load crop model from {os.path.basename(candidate_path)}: {e}")

        # Crop classes
        classes_path = os.path.join(models_dir, "crop_classes.json")
        if os.path.exists(classes_path):
            try:
                with open(classes_path, "r", encoding="utf-8") as f:
                    self.crop_classes = json.load(f)
            except Exception as e:
                print(f"[ML ERROR] Failed to load crop classes: {e}")

        # Crop centroids & OOD thresholds (pre-convert to float32 numpy matrices)
        centroids_path = os.path.join(models_dir, "crop_centroids.json")
        if os.path.exists(centroids_path):
            try:
                with open(centroids_path, "r", encoding="utf-8") as f:
                    self.crop_centroids = json.load(f)
                for crop_name, meta in self.crop_centroids.items():
                    threshold = float(meta.get("ood_threshold", 0.65))
                    if "centroids" in meta:
                        mat = np.asarray(meta["centroids"], dtype=np.float32)
                    else:
                        mat = np.asarray([meta["centroid"]], dtype=np.float32)
                    self._centroid_cache[crop_name] = (mat, threshold)
            except Exception as e:
                print(f"[ML ERROR] Failed to load crop centroids: {e}")

        # 2. Load Disease Model (prefer .h5 first for fast, reliable Keras loading; fallback to .keras)
        disease_candidates = [
            os.path.join(models_dir, "disease_model.h5"),
            os.path.join(models_dir, "disease_model.keras"),
        ]
        for candidate_path in disease_candidates:
            if os.path.exists(candidate_path):
                try:
                    self.disease_model = tf.keras.models.load_model(candidate_path, compile=False)
                    print(f"[ML SUCCESS] Disease Model loaded from {os.path.basename(candidate_path)}.")
                    break
                except Exception as e:
                    print(f"[ML WARNING] Failed to load disease model from {os.path.basename(candidate_path)}: {e}")

        # Disease classes
        disease_classes_path = os.path.join(models_dir, "class_names.json")
        if os.path.exists(disease_classes_path):
            try:
                with open(disease_classes_path, "r", encoding="utf-8") as f:
                    raw_mapping = json.load(f)
                if isinstance(raw_mapping, dict):
                    self.disease_classes = [
                        raw_mapping[str(i)] if str(i) in raw_mapping else raw_mapping[i]
                        for i in range(len(raw_mapping))
                    ]
                else:
                    self.disease_classes = list(raw_mapping)
            except Exception as e:
                print(f"[ML ERROR] Failed to load disease class names: {e}")

        # Precompute allowed class indices per crop to avoid repeated O(N) list.index() scans
        if self.disease_classes:
            class_to_idx = {cls_name: idx for idx, cls_name in enumerate(self.disease_classes)}
            for crop_key, crop_info in SUPPORTED_CROPS_INFO.items():
                allowed = [c for c in crop_info.get("disease_classes", []) if c in class_to_idx]
                indices = np.asarray([class_to_idx[c] for c in allowed], dtype=np.int32)
                self._allowed_class_map[crop_key] = (allowed, indices)

        # Disease Info / Recommendations (shared in-memory cache)
        try:
            from database.db import get_disease_info_cache
            self.disease_info = get_disease_info_cache()
        except Exception:
            info_path = os.path.join(BASE_DIR, "database", "disease_info.json")
            if os.path.exists(info_path):
                try:
                    with open(info_path, "r", encoding="utf-8") as f:
                        self.disease_info = json.load(f)
                except Exception as e:
                    print(f"[ML ERROR] Failed to load disease info: {e}")
                    self.disease_info = {}

        # Compile static tf.function inference graphs and run warm-up at startup
        dummy = tf.zeros((1, 224, 224, 3), dtype=tf.float32)
        if self.crop_dual_model is not None:
            @tf.function(
                input_signature=[tf.TensorSpec(shape=(1, 224, 224, 3), dtype=tf.float32)],
                reduce_retracing=True,
            )
            def _crop_dual_fn(x):
                return self.crop_dual_model(x, training=False)

            self._crop_infer = _crop_dual_fn
            _ = self._crop_infer(dummy)
        elif self.crop_model is not None:
            @tf.function(
                input_signature=[tf.TensorSpec(shape=(1, 224, 224, 3), dtype=tf.float32)],
                reduce_retracing=True,
            )
            def _crop_only_fn(x):
                return None, self.crop_model(x, training=False)

            self._crop_infer = _crop_only_fn
            _ = self._crop_infer(dummy)

        if self.disease_model is not None:
            @tf.function(
                input_signature=[tf.TensorSpec(shape=(1, 224, 224, 3), dtype=tf.float32)],
                reduce_retracing=True,
            )
            def _disease_fn(x):
                return self.disease_model(x, training=False)

            self._disease_infer = _disease_fn
            _ = self._disease_infer(dummy)

        self.init_time_sec = round(time.perf_counter() - t_start, 3)
        print(f"[TIMING] CropSystemValidator models loaded & warmed up in {self.init_time_sec:.3f}s")

    @staticmethod
    def _to_rgb(img_pil):
        return img_pil if img_pil.mode == "RGB" else img_pil.convert("RGB")

    def _check_foliar_array(self, arr):
        """Foliar & variance check on an already-decoded (128, 128, 3) float32 array."""
        std_dev = float(np.std(arr))
        if std_dev < 14.0:
            return False, "Image appears blank, uniformly colored, or lacks visual detail."

        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        green_foliage = (g > r * 1.04) & (g > b * 1.04) & (g > 30)
        green_ratio = float(np.mean(green_foliage))

        yellow_foliage = (r > 60) & (g > 60) & (r > b * 1.15) & (g > b * 1.15)
        brown_foliage = (r > 38) & (g > 24) & (r > g * 1.04) & (g > b * 1.04) & (r < 215) & (b < 115)
        foliar_coverage = float(np.mean(green_foliage | yellow_foliage | brown_foliage))

        if green_ratio < 0.03:
            return False, "Image does not appear to contain plant leaf foliage (no chlorophyll vegetation detected)."

        if foliar_coverage < 0.08:
            return False, "Image does not appear to contain plant foliage or leaf structures."

        return True, None

    def _check_fruit_array(self, arr):
        """Fruit rejection check on an already-decoded (128, 128, 3) float32 array."""
        r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
        is_red_fruit = (r > 160) & (r > g * 1.5) & (r > b * 1.5)
        is_orange_fruit = (r > 190) & (g > 100) & (g < 170) & (b < 60)
        fruit_pixel_ratio = float(np.mean(is_red_fruit | is_orange_fruit))

        if fruit_pixel_ratio > 0.40:
            gray = np.mean(arr, axis=2)
            grad_x = np.abs(gray[:, 1:] - gray[:, :-1])
            grad_y = np.abs(gray[1:, :] - gray[:-1, :])
            edge_density = float(np.mean(grad_x > 18) + np.mean(grad_y > 18)) / 2.0
            if edge_density < 0.08:
                return True, "The uploaded image appears to contain a fruit rather than a single crop leaf."

        return False, None

    def check_foliar_integrity(self, img_pil):
        """
        Validates whether image contains plant foliage/leaf features.
        Rejects blank, solid color, furniture, human, metallic, or non-vegetation images.
        """
        img_rgb = self._to_rgb(img_pil).resize((128, 128))
        arr = np.asarray(img_rgb, dtype=np.float32)
        return self._check_foliar_array(arr)

    def check_fruit_content(self, img_pil):
        """
        Detects isolated fruit photos (spherical smooth fruit with specular highlight and no vein structures).
        """
        img_rgb = self._to_rgb(img_pil).resize((128, 128))
        arr = np.asarray(img_rgb, dtype=np.float32)
        return self._check_fruit_array(arr)

    def _validate_and_classify_crop_tensor(self, x_tensor):
        """Run single-pass crop feature extraction + softmax classification on a (1, 224, 224, 3) tensor."""
        if self._crop_infer is None or not self.crop_classes:
            return False, None, None, None, "Crop classification model is not available."

        feat_tensor, preds_tensor = self._crop_infer(x_tensor)
        preds = preds_tensor.numpy()[0]
        top_idx = int(np.argmax(preds))
        top_crop = self.crop_classes[top_idx]
        top_prob = float(preds[top_idx])

        cosine_sim = None
        ood_threshold = 0.65
        if feat_tensor is not None and top_crop in self._centroid_cache:
            feat = feat_tensor.numpy()[0]
            feat_norm = feat / (np.linalg.norm(feat) + 1e-7)
            centroid_mat, ood_threshold = self._centroid_cache[top_crop]
            cosine_sim = float(np.max(centroid_mat @ feat_norm))

        is_ood = False
        if cosine_sim is not None and cosine_sim < ood_threshold:
            is_ood = True
        elif top_prob < 0.45:
            is_ood = True

        if is_ood:
            sim_str = f"{cosine_sim:.3f}" if cosine_sim is not None else "N/A"
            return (
                False,
                top_crop,
                top_prob,
                cosine_sim,
                f"Image does not match the visual and structural features of supported crops (similarity: {sim_str} < threshold: {ood_threshold:.3f}).",
            )

        return True, top_crop, top_prob, cosine_sim, None

    def validate_and_classify_crop(self, img_pil):
        """
        Stage 2: Run Crop Classifier & Centroid-based OOD validation.
        Returns: (is_supported, crop_name, confidence, cosine_sim, reason)
        """
        if self._crop_infer is None or not self.crop_classes:
            return False, None, None, None, "Crop classification model is not available."

        img_resized = self._to_rgb(img_pil).resize((224, 224))
        img_arr = np.expand_dims(np.asarray(img_resized, dtype=np.float32), 0)
        x_tensor = tf.convert_to_tensor(img_arr, dtype=tf.float32)
        return self._validate_and_classify_crop_tensor(x_tensor)

    def diagnose_leaf_image(self, img_pil):
        """
        Full End-to-End Hierarchical Crop-Constrained Diagnosis Pipeline on an open PIL Image.
        Avoids redundant disk reads, RGB conversions, and duplicate model passes.
        """
        t_total_start = time.perf_counter()

        # Step A & B: Single RGB conversion + single 128x128 resize for foliar & fruit gates
        t_pre_start = time.perf_counter()
        img_rgb = self._to_rgb(img_pil)
        arr_128 = np.asarray(img_rgb.resize((128, 128)), dtype=np.float32)

        is_foliar, foliar_reason = self._check_foliar_array(arr_128)
        if not is_foliar:
            return {
                "status": "invalid_image",
                "title": "Non-Foliar / Invalid Image",
                "message": foliar_reason or "Image does not appear to contain a plant leaf.",
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
                "timings": {
                    "preprocess_ms": round((time.perf_counter() - t_pre_start) * 1000, 2),
                    "crop_inference_ms": 0.0,
                    "disease_inference_ms": 0.0,
                    "total_ms": round((time.perf_counter() - t_total_start) * 1000, 2),
                },
            }

        is_fruit, fruit_reason = self._check_fruit_array(arr_128)
        if is_fruit:
            return {
                "status": "invalid_image",
                "title": "Fruit / Non-Leaf Image Detected",
                "message": fruit_reason,
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
                "timings": {
                    "preprocess_ms": round((time.perf_counter() - t_pre_start) * 1000, 2),
                    "crop_inference_ms": 0.0,
                    "disease_inference_ms": 0.0,
                    "total_ms": round((time.perf_counter() - t_total_start) * 1000, 2),
                },
            }

        # Single 224x224 resize & tensor conversion shared by both crop and disease models
        img_224 = img_rgb.resize((224, 224))
        img_arr = np.expand_dims(np.asarray(img_224, dtype=np.float32), 0)
        x_tensor = tf.convert_to_tensor(img_arr, dtype=tf.float32)
        preprocess_ms = (time.perf_counter() - t_pre_start) * 1000.0

        # Step C: Supported Crop Validation & OOD Gate (single pass)
        t_crop_start = time.perf_counter()
        is_supported_crop, detected_crop, crop_prob, cos_sim, _ = self._validate_and_classify_crop_tensor(x_tensor)
        crop_inf_ms = (time.perf_counter() - t_crop_start) * 1000.0

        if not is_supported_crop:
            total_ms = (time.perf_counter() - t_total_start) * 1000.0
            print(
                f"[TIMING] Leaf rejected (OOD: {detected_crop}) | "
                f"preprocess={preprocess_ms:.1f}ms crop_infer={crop_inf_ms:.1f}ms total={total_ms:.1f}ms"
            )
            return {
                "status": "unsupported_crop",
                "title": "Unsupported Crop",
                "message": "This image does not appear to belong to a crop supported by the current model.",
                "detected_candidate": detected_crop,
                "cosine_similarity": cos_sim,
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
                "timings": {
                    "preprocess_ms": round(preprocess_ms, 2),
                    "crop_inference_ms": round(crop_inf_ms, 2),
                    "disease_inference_ms": 0.0,
                    "total_ms": round(total_ms, 2),
                },
            }

        # Step D: Crop-Constrained Disease Classification
        crop_info = SUPPORTED_CROPS_INFO.get(detected_crop, {})
        allowed_classes, allowed_indices = self._allowed_class_map.get(detected_crop, ([], np.empty(0, dtype=np.int32)))

        if not crop_info.get("disease_classes") or self._disease_infer is None:
            return {
                "status": "unsupported_crop",
                "title": "Unsupported Crop",
                "message": f"Disease classification is not configured for {detected_crop}.",
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
            }

        if len(allowed_indices) == 0:
            return {
                "status": "unsupported_crop",
                "title": f"{crop_info.get('display_name', detected_crop)} Model Pending Training",
                "message": f"The pathology catalog for {crop_info.get('display_name', detected_crop)} is registered, but CNN weights must be fine-tuned with training leaf images before live inference can be enabled.",
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
            }

        t_dis_start = time.perf_counter()
        raw_disease_preds = self._disease_infer(x_tensor).numpy()[0]
        disease_inf_ms = (time.perf_counter() - t_dis_start) * 1000.0

        # Extract probabilities strictly for the allowed classes of this validated crop
        allowed_scores = raw_disease_preds[allowed_indices].astype(np.float64)
        total_sub_score = float(np.sum(allowed_scores)) + 1e-9
        norm_sub_scores = allowed_scores / total_sub_score

        best_sub_idx = int(np.argmax(norm_sub_scores))
        chosen_class = allowed_classes[best_sub_idx]
        chosen_sub_conf = float(norm_sub_scores[best_sub_idx])

        total_ms = (time.perf_counter() - t_total_start) * 1000.0
        print(
            f"[TIMING] Diagnosis={chosen_class} | preprocess={preprocess_ms:.1f}ms "
            f"crop_infer={crop_inf_ms:.1f}ms disease_infer={disease_inf_ms:.1f}ms total={total_ms:.1f}ms"
        )

        # If a soybean leaf is uploaded but disease confidence is ambiguous or doesn't match trained diseases
        if detected_crop == "Soybean" and (chosen_sub_conf < 0.40 or float(np.sum(allowed_scores)) < 0.15):
            return {
                "status": "ambiguous_disease",
                "title": "Uncertain Soybean Condition",
                "message": "Soybean detected, but disease could not be reliably identified.",
                "crop": "Soybean",
                "confidence": round(chosen_sub_conf * 100, 2),
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
                "timings": {
                    "preprocess_ms": round(preprocess_ms, 2),
                    "crop_inference_ms": round(crop_inf_ms, 2),
                    "disease_inference_ms": round(disease_inf_ms, 2),
                    "total_ms": round(total_ms, 2),
                },
            }

        combined_conf = chosen_sub_conf * min(1.0, crop_prob)
        exact_conf = round(combined_conf * 100, 2)

        rec = (self.disease_info or {}).get(chosen_class)
        if not rec:
            crop_display = crop_info.get("display_name", detected_crop)
            disease_display = chosen_class.split("___")[-1].replace("_", " ")
            rec = {
                "class_name": chosen_class,
                "crop_name": crop_display,
                "disease_name": disease_display,
                "description": f"Identified condition: {disease_display} on {crop_display}.",
                "symptoms": ["Visible foliar discoloration or leaf spotting."],
                "prevention": ["Practice crop rotation and avoid overhead watering."],
                "treatment_or_cure": ["Remove affected leaves and monitor plant vigor."],
                "chemical_information": "Consult local agricultural extension service for registered fungicides/bactericides.",
                "disclaimer": "Advisory information is for guidance only.",
            }

        return {
            "status": "success",
            "crop": rec.get("crop_name", crop_info.get("display_name", detected_crop)),
            "disease": rec.get("disease_name", chosen_class.split("___")[-1].replace("_", " ")),
            "class_name": chosen_class,
            "raw_probability": chosen_sub_conf,
            "crop_probability": float(crop_prob),
            "confidence": exact_conf,
            "recommendation": rec,
            "timings": {
                "preprocess_ms": round(preprocess_ms, 2),
                "crop_inference_ms": round(crop_inf_ms, 2),
                "disease_inference_ms": round(disease_inf_ms, 2),
                "total_ms": round(total_ms, 2),
            },
        }

    def diagnose_leaf(self, image_path):
        """
        Full End-to-End Hierarchical Crop-Constrained Diagnosis Pipeline from a file path or file-like stream.
        """
        try:
            with Image.open(image_path) as img:
                img.load()
                return self.diagnose_leaf_image(img)
        except Exception as e:
            return {
                "status": "invalid_image",
                "title": "Invalid Image File",
                "message": f"Unable to read or decode image: {e}",
                "confidence": None,
                "supported_crops": _SUPPORTED_DISPLAY_CROPS,
            }
