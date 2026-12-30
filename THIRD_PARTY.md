# 第三方许可

项目依赖由 `backend/uv.lock`、`frontend/package-lock.json` 和 `tests/package-lock.json` 固定。各依赖保留其原有许可证。

前端构建会收集生产依赖中的许可和声明文件，写入 `dist/THIRD_PARTY_LICENSES.txt`。发布前端构建或容器镜像时请保留该文件。Python 包的许可文件随安装的包元数据分发，制作其他分发形式时应核查其保留情况。

后端依赖中包含 LGPL-3.0-only 的 Psycopg 系列包及 MPL-2.0 许可的包。重新分发这些组件或修改它们时，请核对适用条款和源代码提供义务。项目自身的 Apache-2.0 许可不改变第三方许可。

可选的 Qwen3-Embedding-0.6B 权重不随项目源码分发。其[官方模型卡](https://huggingface.co/Qwen/Qwen3-Embedding-0.6B)标注 Apache-2.0。使用其他模型时请核对各自条款。
