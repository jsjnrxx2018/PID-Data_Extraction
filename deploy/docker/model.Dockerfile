FROM nvidia/cuda:13.0.2-base-ubuntu24.04
ENV NVIDIA_VISIBLE_DEVICES=all \
    NVIDIA_DRIVER_CAPABILITIES=compute,utility \
    LD_LIBRARY_PATH=/opt/rag-model/host-libs:/opt/rag-model/llama-b12359:/opt/rag-model/cudart
WORKDIR /opt/rag-model
COPY runtime/llama-cpp/llama-b12359 /opt/rag-model/llama-b12359
COPY runtime/llama-cpp/cudart-llama-b12359-bin-ubuntu-cuda-12.8-x64 /opt/rag-model/cudart
COPY runtime/llama-cpp/host-libs /opt/rag-model/host-libs
COPY models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf /models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf
EXPOSE 18088
ENTRYPOINT ["/opt/rag-model/llama-b12359/llama-server", "--model", "/models/Qwen3-4B-Instruct-2507-Q4_K_M.gguf", "--alias", "qwen3-4b-instruct-2507-q4km-a06e946", "--host", "0.0.0.0", "--port", "18088", "--ctx-size", "4096", "--parallel", "1", "--n-gpu-layers", "99", "--batch-size", "256", "--ubatch-size", "128", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0", "--flash-attn", "on"]
