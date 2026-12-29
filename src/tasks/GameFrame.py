"""为活动和物品列表统一提供三通道游戏画面。"""
import cv2


def resize_bgr(frame, size=(905, 509), interpolation=cv2.INTER_AREA):
    # 先缩放，避免对整个 4K 窗口先做一次逐像素复制。
    image = cv2.resize(frame, size, interpolation=interpolation)
    if image.ndim == 2:
        return cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
    if image.shape[2] == 4:
        return cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
    return image
