#!/usr/bin/env bash
set -euo pipefail
dest="${PRIVACY_DEPS:?Set a directory for pinned test models}"
mkdir -p "$dest"/{tess,llm,model}
tess=https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0
lm=https://huggingface.co/HuggingFaceTB/SmolLM2-135M-Instruct/resolve/12fd25f77366fa6b3b4b768ec3050bf629380bac
asr=https://huggingface.co/Systran/faster-whisper-tiny/resolve/d90ca5fe260221311c53c58e660288d3deb8d356
get() {
  local url="$1" rel="$2" hash="$3" file="$dest/$2"
  if [[ ! -f "$file" ]] || ! printf '%s  %s\n' "$hash" "$file" | sha256sum -c --status; then
    curl --fail --silent --show-error --location --retry 3 --max-time 180 "$url" --output "$file.part"
    printf '%s  %s\n' "$hash" "$file.part" | sha256sum -c --status
    mv "$file.part" "$file"
  fi
  printf '%s OK\n' "$rel"
}
get "$tess/eng.traineddata" tess/eng.traineddata 7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2
get "$tess/kor.traineddata" tess/kor.traineddata 6b85e11d9bbf07863b97b3523b1b112844c43e713df8b66418a081fd1060b3b2
get "$tess/jpn.traineddata" tess/jpn.traineddata 1f5de9236d2e85f5fdf4b3c500f2d4926f8d9449f28f5394472d9e8d83b91b4d
get "$tess/jpn_vert.traineddata" tess/jpn_vert.traineddata bf1e2640954691797e2dc14f38533e601b59ee37958698ae0f0b81dc6f09c71b
get "$lm/onnx/model_q4.onnx?download=1" llm/model_q4.onnx 933577110303a2964096d19b6f15d3b4639bef7f99481ac0b61d9f3ad72f392a
get "$lm/tokenizer.json?download=1" llm/tokenizer.json 9ca9acddb6525a194ec8ac7a87f24fbba7232a9a15ffa1af0c1224fcd888e47c
get "$lm/config.json?download=1" llm/config.json 8eb740e8bbe4cff95ea7b4588d17a2432deb16e8075bc5828ff7ba9be94d982a
get "$asr/config.json?download=1" model/config.json a73a28cdfe1c43ccc7202fa333d1f89c202477271407ae9a7f19afa52039cac8
get "$asr/model.bin?download=1" model/model.bin dcb76c6586fc06cbdac6dd21f14cfd129cc4cdd9dce19bf4ffa62e59cbe6e6d1
get "$asr/tokenizer.json?download=1" model/tokenizer.json fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab
get "$asr/vocabulary.txt?download=1" model/vocabulary.txt 34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913
