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
| [RapidOCR](https://github.com/RapidAI/RapidOCR), © RapidAI, with the models of [PaddleOCR](https://github.com/PaddlePaddle/PaddleOCR), © PaddlePaddle Authors; [OpenCV](https://opencv.org) | reads code and small signs in pictures, on this PC | Apache-2.0 |
| [Shapely](https://github.com/shapely/shapely) with GEOS, [pyclipper](https://github.com/fonttools/pyclipper), PyYAML, OmegaConf, ANTLR runtime, colorlog, six, tqdm, requests with urllib3, certifi, idna and charset-normalizer | used by RapidOCR | BSD-3-Clause with LGPL-2.1 (GEOS, a library of its own), MIT, MIT, BSD-3-Clause, BSD-3-Clause, MIT, MIT, MPL-2.0 and MIT, Apache-2.0, MIT, MPL-2.0, BSD-3-Clause, MIT |
| [PyWinRT](https://github.com/pywinrt/pywinrt) | calls the text recognition and the music players of Windows | MIT |
| [Python](https://www.python.org) and Tcl/Tk | the program runs on it | PSF, Tcl/Tk licence |
| Pillow, comtypes, uiautomation, mss, sounddevice (PortAudio) | pictures, reading the screen, microphone | MIT-CMU, MIT, Apache-2.0, MIT, MIT |
| [NumPy](https://numpy.org), © NumPy Developers, with [OpenBLAS](https://github.com/OpenMathLib/OpenBLAS) | takes the PC's own sound out of the microphone | BSD-3-Clause |
| [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) with et_xmlfile; [python-docx](https://github.com/python-openxml/python-docx) and [python-pptx](https://github.com/scanny/python-pptx), © Steve Canny | read and write Excel, Word and PowerPoint files | MIT |
| [cryptography](https://github.com/pyca/cryptography), © its contributors, with [OpenSSL](https://www.openssl.org) and cffi | checks the signature of updates | Apache-2.0 or BSD-3-Clause, Apache-2.0, MIT |
| [lxml](https://lxml.de), [XlsxWriter](https://github.com/jmcnamara/XlsxWriter), © John McNamara | used by the two above | BSD-3-Clause, BSD-2-Clause |
| [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) with [PDFium](https://pdfium.googlesource.com/pdfium/), © The PDFium Authors | reads PDF files | BSD-3-Clause, Apache-2.0; all licence texts lie in the program's folder `pypdfium2-*.dist-info` |
| [Manifold](https://github.com/elalish/manifold), © its authors, with its Python part manifold3d | puts solids together and measures them | Apache-2.0 |
| [fontTools](https://github.com/fonttools/fonttools), © Just van Rossum and others | the outlines of letters on designed objects | MIT |
| Microsoft Visual C++ runtime | used by llama.cpp | Microsoft, redistributable |

MIT licence (llama.cpp and the other parts marked MIT): permission is granted, free of charge, to any person obtaining a copy of
the software to use, copy, modify, merge, publish, distribute, sublicense and sell it, provided that the copyright notice and
this permission notice are included. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

Apache licence 2.0: https://www.apache.org/licenses/LICENSE-2.0
