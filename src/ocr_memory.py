"""给本进程的 OpenVINO CPU 动态尺寸缓存设置上限。"""
import logging


class MemoryBoundOcr:
    def onnx_ocr(self, box, image, match, scale_factor, threshold, lib):
        limit_cache(self.executor.ocr_lib(lib))
        return super().onnx_ocr(box, image, match, scale_factor, threshold, lib)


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
