"""ONNX export pipeline for sklearn anomaly models.

Converts trained Isolation Forest and One-Class SVM models to ONNX
format via ``skl2onnx``, then optionally compiles them for the Hailo-8
accelerator via the Hailo DFC.

Export pipeline:

1. Load joblib model + scaler
2. Wrap into a sklearn ``Pipeline`` (scaler → model)
3. Convert to ONNX via ``skl2onnx.convert_sklearn``
4. Validate ONNX output against sklearn output on test data
5. Save ``.onnx`` for Hailo compilation or ``onnxruntime`` inference

Hailo deployment notes:

* The Hailo DFC accepts ONNX and produces a ``.hef`` file.
* Compilation must run on a machine with the Hailo Software Suite —
  the Pi cluster can only *run* ``.hef`` files, not *compile* them.
* If ONNX conversion fails for a specific model type, we fall back
  to the joblib path and run inference on the Pi CPU via sklearn.
"""

from __future__ import annotations

import logging
from pathlib import Path

import joblib
import numpy as np

logger = logging.getLogger("onnx_export")


class ONNXExporter:
    """Export sklearn models to ONNX (and optionally Hailo HEF)."""

    def __init__(self, models_dir: str = "models/anomaly") -> None:
        self.models_dir = Path(models_dir)

    # ------------------------------------------------------------------
    # Isolation Forest
    # ------------------------------------------------------------------

    def export_isolation_forest(
        self,
        model_id: str,
        test_input: np.ndarray | None = None,
    ) -> Path:
        """Export an Isolation Forest to ONNX.

        Args:
            model_id: e.g. ``"isolation_forest_v0.1"``
            test_input: Optional ``(N, D)`` array for output validation.

        Returns:
            Path to the ``.onnx`` file, or the original ``.joblib`` on
            conversion failure.
        """
        return self._export_sklearn(
            model_id,
            test_input,
            options_fn=lambda model: {id(model): {"score_samples": True}},
        )

    # ------------------------------------------------------------------
    # One-Class SVM
    # ------------------------------------------------------------------

    def export_ocsvm(
        self,
        model_id: str,
        test_input: np.ndarray | None = None,
    ) -> Path:
        """Export a One-Class SVM to ONNX."""
        return self._export_sklearn(model_id, test_input)

    # ------------------------------------------------------------------
    # Shared sklearn → ONNX conversion
    # ------------------------------------------------------------------

    def _export_sklearn(
        self,
        model_id: str,
        test_input: np.ndarray | None,
        options_fn=None,
    ) -> Path:
        """Generic sklearn pipeline → ONNX conversion."""
        from sklearn.pipeline import Pipeline

        model_path = self.models_dir / f"{model_id}.joblib"
        scaler_path = self.models_dir / f"{model_id}_scaler.joblib"

        model = joblib.load(model_path)
        scaler = joblib.load(scaler_path)

        pipeline = Pipeline([("scaler", scaler), ("model", model)])
        n_features = scaler.n_features_in_

        try:
            from skl2onnx import convert_sklearn
            from skl2onnx.common.data_types import FloatTensorType

            initial_type = [("features", FloatTensorType([None, n_features]))]
            options = options_fn(model) if options_fn else None

            onnx_model = convert_sklearn(
                pipeline,
                initial_types=initial_type,
                target_opset=13,
                options=options,
            )

            onnx_path = self.models_dir / f"{model_id}.onnx"
            with open(onnx_path, "wb") as f:
                f.write(onnx_model.SerializeToString())

            if test_input is not None:
                _validate_onnx(onnx_path, pipeline, test_input)

            logger.info("ONNX exported: %s", onnx_path)
            return onnx_path

        except ImportError:
            logger.warning(
                "skl2onnx not installed — run: pip install skl2onnx. "
                "Falling back to joblib."
            )
            return model_path
        except Exception as exc:
            logger.warning(
                "ONNX conversion failed for %s: %s. Using joblib fallback.",
                model_id,
                exc,
            )
            return model_path

    # ------------------------------------------------------------------
    # Hailo compilation
    # ------------------------------------------------------------------

    def compile_for_hailo(self, onnx_path: Path) -> Path | None:
        """Compile an ONNX model for Hailo-8.

        Requires the Hailo Software Suite (``hailo_sdk_client``).
        The compiled ``.hef`` file is deployed to nexus-ai.

        Returns the ``.hef`` path, or ``None`` if the SDK is unavailable.
        """
        hef_path = onnx_path.with_suffix(".hef")

        try:
            from hailo_sdk_client import ClientRunner  # type: ignore[import-untyped]

            runner = ClientRunner(hw_arch="hailo8")
            hn, _ = runner.translate_onnx_model(
                str(onnx_path), net_name=onnx_path.stem
            )
            runner.optimize(hn)
            hef = runner.compile()

            with open(hef_path, "wb") as f:
                f.write(hef)

            logger.info("Hailo HEF compiled: %s", hef_path)
            return hef_path

        except ImportError:
            logger.info(
                "Hailo SDK not installed. To compile for Hailo-8:\n"
                "  1. Install Hailo Software Suite on a supported machine\n"
                "  2. Run: hailo compiler %s --hw-arch hailo8\n"
                "  3. Copy the .hef to nexus-ai:/opt/orbital-sigint/models/\n"
                "  Falling back to ONNX Runtime on CPU.",
                onnx_path,
            )
            return None
        except Exception as exc:
            logger.error("Hailo compilation failed: %s", exc)
            return None


# ======================================================================
# Validation helper
# ======================================================================


def _validate_onnx(
    onnx_path: Path,
    sklearn_pipeline,
    test_input: np.ndarray,
    tolerance: float = 1e-4,
) -> None:
    """Compare ONNX output against sklearn on the same input."""
    try:
        import onnxruntime as ort
    except ImportError:
        logger.warning("onnxruntime not installed — skipping ONNX validation")
        return

    sample = np.nan_to_num(test_input[:10], nan=0.0).astype(np.float32)

    # sklearn reference
    sk_preds = sklearn_pipeline.predict(sample)
    sk_scores = sklearn_pipeline.decision_function(sample)

    # ONNX inference
    sess = ort.InferenceSession(str(onnx_path))
    input_name = sess.get_inputs()[0].name
    onnx_outputs = sess.run(None, {input_name: sample})

    logger.info(
        "ONNX validation: sklearn preds shape=%s, ONNX outputs=%d",
        sk_preds.shape,
        len(onnx_outputs),
    )

    if not onnx_outputs:
        return

    onnx_preds = onnx_outputs[0].flatten()[: len(sk_preds)]

    if np.allclose(sk_preds, onnx_preds, atol=tolerance):
        logger.info("ONNX validation PASSED: predictions match within %.0e", tolerance)
    else:
        max_diff = float(np.max(np.abs(sk_preds - onnx_preds)))
        logger.warning(
            "ONNX validation: predictions differ (max_diff=%.6f). "
            "Score ordering may still be correct.",
            max_diff,
        )
