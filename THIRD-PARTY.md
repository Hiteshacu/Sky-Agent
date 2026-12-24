# Open-source parts

| Part | What it does | Licence |
|---|---|---|
| [llama.cpp](https://github.com/ggml-org/llama.cpp) b13598, © the ggml authors | runs the offline AI | MIT |
| [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B), © Alibaba Cloud; file made by [Unsloth](https://huggingface.co/unsloth/Qwen3.5-0.8B-GGUF) | the offline AI | Apache-2.0 |
| [Ollama](https://github.com/ollama/ollama) 0.40.25, © Ollama; only if you press "Run on open source model", with its own installer | runs the larger AI for longer tasks | MIT |
| [Qwen3.5](https://huggingface.co/Qwen) 9B or 4B, © Alibaba Cloud; downloaded by Ollama | the larger AI for longer tasks | Apache-2.0 |
| [LLVM OpenMP runtime](https://openmp.llvm.org) | used by llama.cpp | Apache-2.0 with LLVM exceptions |
| [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) and [ONNX Runtime](https://github.com/microsoft/onnxruntime) | run the speech recognition | Apache-2.0, MIT |
| [Moonshine](https://github.com/moonshine-ai/moonshine), © Useful Sensors | the English speech recognition | MIT |
| [Parakeet TDT 110M](https://huggingface.co/nvidia/parakeet-tdt_ctc-110m), © NVIDIA; converted for sherpa-onnx by its authors (8-bit) | the second English speech recognition | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Parakeet Ultra](https://huggingface.co/moondream/parakeet-ultra), © Moondream, trained further from [NVIDIA's Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3), © NVIDIA; converted for sherpa-onnx by its authors (8-bit) | “Better hearing”, only downloaded when it is switched on | [CC-BY-4.0](https://creativecommons.org/licenses/by/4.0/) |
| [Silero VAD](https://github.com/snakers4/silero-vad), © Silero Team; 8-bit file made by the sherpa-onnx authors | tells voices from noise | MIT |
| [PyWinRT](https://github.com/pywinrt/pywinrt) | calls the text recognition of Windows | MIT |
| [Python](https://www.python.org) and Tcl/Tk | the program runs on it | PSF, Tcl/Tk licence |
| Pillow, comtypes, uiautomation, mss, sounddevice (PortAudio) | pictures, reading the screen, microphone | MIT-CMU, MIT, Apache-2.0, MIT, MIT |
| Microsoft Visual C++ runtime | used by llama.cpp | Microsoft, redistributable |

MIT licence (llama.cpp and the other parts marked MIT): permission is granted, free of charge, to any person obtaining a copy of
the software to use, copy, modify, merge, publish, distribute, sublicense and sell it, provided that the copyright notice and
this permission notice are included. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

Apache licence 2.0: https://www.apache.org/licenses/LICENSE-2.0
