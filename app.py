import streamlit as st
import tensorflow as tf
import numpy as np
import cv2
from PIL import Image

# --------------------------------------------------
# CONFIG
# --------------------------------------------------
MODEL_PATH = "final_fibrosis_model.keras"   # keep model in same folder
IMG_SIZE = 224
THRESHOLD = 0.4

st.set_page_config(
    page_title="Post-COVID Fibrosis Screening",
    layout="wide"
)

# --------------------------------------------------
# LOAD MODEL (CACHE SAFE)
# --------------------------------------------------
@st.cache_resource
def load_model():
    return tf.keras.models.load_model(MODEL_PATH)

model = load_model()

# --------------------------------------------------
# FIND LAST CONVOLUTION LAYER
# --------------------------------------------------
def get_last_conv_layer(model):
    for layer in reversed(model.layers):
        if isinstance(layer, tf.keras.layers.Conv2D):
            return layer.name
    raise ValueError("No Conv2D layer found")

LAST_CONV = get_last_conv_layer(model)

# --------------------------------------------------
# IMAGE PREPROCESSING
# --------------------------------------------------
def preprocess_image(img):
    img = np.array(img)
    img = cv2.resize(img, (IMG_SIZE, IMG_SIZE))
    img = img.astype("float32") / 255.0
    return np.expand_dims(img, axis=0)

# --------------------------------------------------
# GRAD-CAM (KERAS 3 SAFE – FINAL FIX)
# --------------------------------------------------
def compute_gradcam(model, image_tensor, layer_name):

    conv_layer = model.get_layer(layer_name)

    # CRITICAL FIX: force single tensor output
    model_output = model.outputs[0]

    grad_model = tf.keras.models.Model(
        inputs=model.inputs,
        outputs=[conv_layer.output, model_output]
    )

    with tf.GradientTape() as tape:
        conv_out, preds = grad_model(image_tensor)
        loss = preds[:, 0]

    grads = tape.gradient(loss, conv_out)
    pooled_grads = tf.reduce_mean(grads, axis=(0, 1, 2))

    conv_out = conv_out[0]
    heatmap = tf.reduce_sum(conv_out * pooled_grads, axis=-1)

    heatmap = tf.maximum(heatmap, 0)
    heatmap /= tf.reduce_max(heatmap) + 1e-8

    return heatmap.numpy(), float(preds.numpy()[0][0])

# --------------------------------------------------
# HEATMAP OVERLAY
# --------------------------------------------------
def overlay_heatmap(original, heatmap, alpha=0.4):
    heatmap = cv2.resize(heatmap, (IMG_SIZE, IMG_SIZE))
    heatmap = np.uint8(255 * heatmap)
    heatmap = cv2.applyColorMap(heatmap, cv2.COLORMAP_JET)
    return cv2.addWeighted(original, 1 - alpha, heatmap, alpha, 0)

# --------------------------------------------------
# SIDEBAR (UNCHANGED — AS REQUESTED)
# --------------------------------------------------
st.sidebar.header("ℹ️Project Info")
st.sidebar.write(
    """
    **Model:** Fine-tuned ResNet50  
    **Task:** Fibrosis vs Normal  
    **Explainability:** Grad-CAM  
    **Use-case:** Screening support
    """
)

st.sidebar.markdown(
    """
**⚠️Clinical Disclaimer**  
This system is a **screening & decision-support tool** designed to
identify **high-risk cases early**.  
It does **not replace radiologists, CT scans, or clinical judgment**.
"""
)

# --------------------------------------------------
# MAIN UI
# --------------------------------------------------
st.title("Post-COVID Lung Fibrosis Screening")
st.write("Upload a chest X-ray image to assess fibrosis risk.")

uploaded_file = st.file_uploader(
    "Upload X-ray Image",
    type=["png", "jpg", "jpeg"]
)

if uploaded_file is not None:
    image = Image.open(uploaded_file).convert("RGB")
    input_tensor = preprocess_image(image)

    heatmap, prob = compute_gradcam(model, input_tensor, LAST_CONV)

    prediction = "Fibrosis Risk" if prob > THRESHOLD else "Low Risk"
    risk_level = (
        "High" if prob >= 0.7 else
        "Moderate" if prob >= 0.4 else
        "Low"
    )

    original = cv2.resize(np.array(image), (IMG_SIZE, IMG_SIZE))
    overlay = overlay_heatmap(original, heatmap)

    col1, col2, col3 = st.columns(3)

    with col1:
        st.image(original, caption="Original X-ray", use_column_width=True)

    with col2:
        st.image(heatmap, caption="Grad-CAM Heatmap", use_column_width=True)

    with col3:
        st.image(overlay, caption="Overlay Visualization", use_column_width=True)

    st.markdown("---")
    st.subheader("Prediction Result")

    st.write(f"**Prediction:** {prediction}")
    st.write(f"**Probability:** `{prob:.2f}`")
    st.write(f"**Risk Level:** `{risk_level}`")

    if risk_level == "High":
        st.error("High probability of fibrosis-like patterns detected.")
    elif risk_level == "Moderate":
        st.warning("Moderate risk — follow-up recommended.")
    else:
        st.success("Low risk — no strong fibrosis patterns detected.")
