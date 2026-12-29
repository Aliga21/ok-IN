"""限制识别占用，只复用短时间内完全相同的小图结果。"""
from collections import OrderedDict
from copy import copy
import logging
from threading import Lock
from time import monotonic

from ok.feature.Box import find_boxes_by_name


_cache_lock = Lock()


class MemoryBoundOcr:
    def onnx_ocr(self, box, image, match, scale_factor, threshold, lib):
        executor = self.executor
        engine = executor.ocr_lib(lib)
        limit_cache(engine)
        if not image.size or image.nbytes > 1024 * 1024:
            return super().onnx_ocr(box, image, match, scale_factor, threshold, lib)

        # 先读本次画面。即使对象被原地重用，也须逐字节相同才能命中。
        origin = (box.x, box.y) if box is not None else None
        options = executor.config.get('ocr')
        simplify = isinstance(options, dict) and bool(options.get('auto_simplify'))
        key = (origin, image.shape, image.dtype, scale_factor, threshold, lib, executor.locale.name(), simplify)
        pixels = image.tobytes() if image.flags.c_contiguous else image.copy(order='C').tobytes()
        with _cache_lock:
            cache = vars(engine).setdefault('_ok_in_recent', OrderedDict())
            entry = cache.get(key)
        if entry is not None:
            stamp, previous, boxes, translation, fixes = entry
            if (monotonic() - stamp < 2 and previous == pixels
                    and translation is executor.ocr_po_translation and fixes == executor.text_fix):
                result = [copy(b) for b in boxes]
                selected = result if match is None else find_boxes_by_name(result, match)
                return selected, result
        selected, result = super().onnx_ocr(box, image, match, scale_factor, threshold, lib)
        entry = (monotonic(), pixels, [copy(b) for b in result],
                 executor.ocr_po_translation, executor.text_fix.copy())
        with _cache_lock:
            cache[key] = entry
            cache.move_to_end(key)
            if len(cache) > 8:
                cache.popitem(last=False)
        return selected, result


def limit_cache(engine):
    """同一个引擎由各任务共用，在首次读图前配置一次。"""
    if getattr(engine, '_ok_in_cache_checked', False):
        return
    engine._ok_in_cache_checked = True
    for stage in (getattr(engine, 'text_detector', None), getattr(engine, 'text_recognizer', None)):
        if not getattr(stage, 'is_openvino', False) or getattr(stage, 'force_shape', None):
            continue
        try:
            if list(stage.session.get_property('EXECUTION_DEVICES')) != ['CPU']:
                continue
            # 此属性必须在编译时指定。沿用原模型与动态尺寸，不缩放、不改动题目和选项。
            import openvino as ov
            core = ov.Core()
            model = core.read_model(stage.model_dir)
            model.reshape({model.inputs[0].any_name: [-1, 3, -1, -1]})
            stage.session = core.compile_model(model, 'CPU', {'CPU_RUNTIME_CACHE_CAPACITY': 8})
        except (ImportError, AttributeError, TypeError, ValueError, RuntimeError, OSError) as exc:
            # 使用不同版本的运行库时，保留原来的可用会话。
            logging.getLogger(__name__).warning('未能限制文字识别缓存，沿用默认设置：%s', exc)
