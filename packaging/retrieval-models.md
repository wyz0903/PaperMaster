# Offline retrieval models

PaperMaster converts two English models to the Open Neural Network Exchange format with [the export script](https://github.com/wyz0903/PaperMaster/blob/main/packaging/export_models.py). The tokenizer files are copied from the same revisions. Both models run locally.

- [Beijing Academy of Artificial Intelligence, bge-small-en-v1.5](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a). The encoder returns a normalized 384-dimensional embedding of the first token. See the MIT license in LICENSE-BGE.txt.
- [cross-encoder/ms-marco-MiniLM-L6-v2](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/233902d25c440f23af6f7d6e94d2946bac0bee0a). The passage reranker returns one relevance score per pair. The export uses dynamic quantization with signed eight-bit weights. See the Apache License, Version 2.0 in LICENSE-MiniLM.txt.
