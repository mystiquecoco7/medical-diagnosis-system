# modules/image_analysis/image_processor.py
import cv2
import numpy as np

class MedicalImageProcessor:
    """医学图像预处理层 - 专攻胸部X光片特征增强"""
    

    @staticmethod
    def preprocess_chest_xray(image_path: str) -> np.ndarray:
        """
        读取图片并进行有限自适应直方图均衡化 (CLAHE)
        """
        # 1. 以灰度模式读取胸片
        img = cv2.imread(image_path, cv2.IMREAD_GRAYSCALE)
        if img is None:
            raise FileNotFoundError(f"无法读取图片文件: {image_path}")
        
        # 2. 应用 CLAHE
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced_img = clahe.apply(img)
        
        # 3. 缩放到 224x224
        resized_img = cv2.resize(enhanced_img, (224, 224))
        
        # 4. 转 BGR
        bgr_img = cv2.cvtColor(resized_img, cv2.COLOR_GRAY2BGR)
        
        # 5. 归一化
        normalized_img = bgr_img.astype(np.float32) / 255.0
        return normalized_img
