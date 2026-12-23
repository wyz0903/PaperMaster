"""Prepare the offline English passage encoder and evidence reranker."""
from pathlib import Path
from shutil import copyfile
from urllib.request import urlretrieve

from huggingface_hub import snapshot_download
from onnxruntime.quantization import QuantType, quantize_dynamic
import torch
from transformers import AutoModel, AutoModelForSequenceClassification


ROOT = Path(__file__).resolve().parents[1] / ".build"
MODELS = ROOT / "retrieval-models"


class Export(torch.nn.Module):
    def __init__(self, source, encoder):
        super().__init__()
        self.encoder = encoder
        model = AutoModel if encoder else AutoModelForSequenceClassification
        self.model = model.from_pretrained(source, attn_implementation="eager", use_safetensors=True)

    def forward(self, input_ids, attention_mask, token_type_ids):
        output = self.model(input_ids=input_ids, attention_mask=attention_mask, token_type_ids=token_type_ids)
        if self.encoder:
            return torch.nn.functional.normalize(output.last_hidden_state[:, 0], dim=1)
        return output.logits.flatten()


def export(name, repo, revision):
    source = Path(snapshot_download(repo, revision=revision,
                                    allow_patterns=["config.json", "model.safetensors", "tokenizer.json"]))
    copyfile(source / "tokenizer.json", MODELS / f"{name}.json")
    model = Export(source, name == "encoder").eval()
    inputs = ["input_ids", "attention_mask", "token_type_ids"]
    sample = torch.ones(2, 16, dtype=torch.long)
    path = ROOT / f"{name}.onnx"
    torch.onnx.export(model, (sample, sample, torch.zeros_like(sample)), str(path), dynamo=False,
                      input_names=inputs, output_names=["result"], opset_version=17,
                      dynamic_axes={key: {0: "batch", 1: "sequence"} for key in inputs} |
                                   {"result": {0: "batch"}})
    if name == "encoder":
        copyfile(path, MODELS / path.name)
    else:
        quantize_dynamic(path, MODELS / path.name, per_channel=True, weight_type=QuantType.QInt8)


if __name__ == "__main__":
    MODELS.mkdir(parents=True, exist_ok=True)
    export("encoder", "BAAI/bge-small-en-v1.5", "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a")
    export("reranker", "cross-encoder/ms-marco-MiniLM-L6-v2", "233902d25c440f23af6f7d6e94d2946bac0bee0a")
    urlretrieve("https://raw.githubusercontent.com/FlagOpen/FlagEmbedding/master/LICENSE", MODELS / "LICENSE-BGE.txt")
    urlretrieve("https://www.apache.org/licenses/LICENSE-2.0.txt", MODELS / "LICENSE-MiniLM.txt")
