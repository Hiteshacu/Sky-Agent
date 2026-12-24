# Research: agents that use a computer, and AI that designs objects

Read in December 2026 for "design the back cover of this phone" and for drawing with the cursor. Mostly the summary and the results of each paper were read, not every page. The numbers are the authors' own; none was measured again here. "In Sky" says what came of it.

## In one minute

1. **Do not let the AI click through a CAD program.** The best agent did 17.5 % of 200 FreeCAD tasks that way, an expert 87 % (CADWorld). Sky's AI writes a short plan, and a program builds it.
2. **Do not let it write Blender code either.** Open models fail to write code that runs in more than 75 % of the geometry tasks (BlenderGym), and new Blender versions break old code (3DCodeBench). In Sky the AI writes no code at all.
3. **Named sizes, looked up, not guessed.** Plans with named sizes and a look into the real specification helped most (CRAFT). In Sky a size from the web counts only if the page really says it.
4. **A measuring program has to judge, not the AI.** Accepting every "improvement" of the AI made results worse, 0.546 → 0.501 (VISTA-CAD). Sky takes a change only if fewer faults are measured afterwards.
5. **Loose parts are the most common fault** (3DCodeBench). Sky measures that on the solid.
6. **Commands beat clicks where there are any** (CUA-Universe: 57 % fewer steps). Sky uses the program's own way first, then the screen.
7. **Agents say "done" too early** (critic with a memory, Latent Failure). Sky looks before it says so.

## AI that designs objects

| Paper | What it found | In Sky |
|---|---|---|
| [CADWorld](https://arxiv.org/abs/2609.16251) | 200 FreeCAD tasks by mouse: best agent 17.5 %, expert 87 % | a plan, no clicking |
| [3DCodeBench](https://arxiv.org/abs/2606.01057) | parts that do not touch are the main fault; Blender 5 broke old code | loose parts are measured; one tested Blender script |
| [CRAFT](https://arxiv.org/html/2611.00076) | a plan with named sizes; looking up the specification helped most | `design.py`: values and formulas |
| [VISTA-CAD](https://arxiv.org/abs/2612.02631v1) | a fixed judge has to decide which edit is kept | a change counts only with fewer faults |
| [ReliCAD](https://arxiv.org/html/2609.22325), [ProCAD](https://arxiv.org/html/2602.03045v1) | find what is missing and ask; invalid results 4.8 % → 0.9 % | asks which device; tells which sizes it chose itself |
| [IterCAD](https://arxiv.org/pdf/2606.13368), [CADDesigner](https://arxiv.org/html/2508.01031) | design, look, correct, again | up to 6 corrections with measured faults |
| [From Idea to CAD](https://arxiv.org/html/2503.04417v1), [ArtiCAD](https://arxiv.org/html/2604.10992v1), [ToolCAD](https://arxiv.org/html/2604.07960v2) | several roles or tools for one design | first what it needs, then sizes, then shape |
| [Text2CAD-Bench](https://arxiv.org/html/2605.18430v1), [Text-to-CadQuery](https://arxiv.org/html/2505.06507), [P3D-Bench](https://arxiv.org/pdf/2606.11152), [CADAgentBench](https://arxiv.org/pdf/2612.06015), [CIT-CAD](https://arxiv.org/pdf/2609.07434), [3DHarnessBench](https://arxiv.org/html/2609.06535v2) | how to test it: does it build, are size and shape right | `practice/design_things.py` judges the finished files, not the plan |
| [BlenderGym](https://arxiv.org/html/2504.01786), [BlenderLLM](https://github.com/FreedomIntelligence/BlenderLLM), [SceneCraft](https://arxiv.org/pdf/2403.01248), [3DCodeFactory](https://arxiv.org/pdf/2611.28783), [ShapeCraft](https://arxiv.org/pdf/2510.17603), [survey](https://arxiv.org/pdf/2612.17181) | AI that writes Blender code; weak with small open models | not used, see 2. |

## Agents that use the screen

| Paper | What it found | In Sky |
|---|---|---|
| [CUA-Universe](https://arxiv.org/html/2609.05374v1), [CUA-Master](https://arxiv.org/abs/2611.03126), [Hybrid Computer Use](https://arxiv.org/pdf/2610.41432), [UltraCUA](https://arxiv.org/pdf/2510.17790) | commands and clicks together: 43 to 57 % fewer steps | own ways first (`agent.own_way`), screen second |
| [HybridCUA](https://arxiv.org/abs/2609.38008v1) | giving a small model more tools without training made it worse, by 2.5 to 11.5 points | the program chooses the way, the small model gets few choices |
| [OSWorld 2.0](https://arxiv.org/html/2606.29537), [MCPWorld](https://arxiv.org/pdf/2506.07672), [EngiWorld](https://arxiv.org/html/2609.37686) | long real tasks still mostly fail | long tasks are cut into checked pieces |
| [VeriCUA](https://arxiv.org/pdf/2610.40578), [critic with a memory](https://arxiv.org/pdf/2606.11078), [Latent Failure](https://arxiv.org/pdf/2610.27645), [Lost in Recovery](https://arxiv.org/pdf/2610.27954) | agents stop too early or lose themselves while repairing | a second look at the end; repairs touch only what is wrong |
| [OpenGCUA](https://arxiv.org/html/2610.22200v1), [Qwen-UI-Agent](https://arxiv.org/pdf/2607.28227), surveys [1](https://arxiv.org/pdf/2609.02309), [2](https://arxiv.org/html/2412.13501v2) | how such models are built and trained | nothing yet; possible next models |

## Moving the cursor and drawing

| Paper | What it found | In Sky |
|---|---|---|
| [GUI-Cursor](https://arxiv.org/html/2509.21552v2), [GUI-Spotlight](https://arxiv.org/pdf/2510.04039), [BAMI](https://arxiv.org/pdf/2605.06664), [GroundAnything](https://arxiv.org/pdf/2609.39600), [ScreenSpot-Pro](https://gui-agent.github.io/grounding-leaderboard/) | hitting small buttons from a picture is hard; look closer, move, look again | places come from Windows itself (UI Automation), exact to the pixel; pictures only where that fails |
| [PSBench](https://lacuna.tiptreesystems.com/work/psbench-editing-image-via-gui-agents-in-photoshop/wrk_07745f0ac0142ef56ef7e83bc45b44be) | in Photoshop, 67 % of the errors: the right button was not found | pencil, fill and colours are found by name |
| [SketchAgent](https://arxiv.org/html/2411.17673v1) | a language model can draw on a grid with numbers, in strokes that are made smooth | `sketch.py`: grid of 100, smooth curves |
| [One Part at a Time](https://arxiv.org/html/2603.19500v2), [GenClaw](https://arxiv.org/html/2605.30248.pdf) | draw part by part, look in between | after each stroke it looks whether ink is there |

## How Skydive did in the same kind of work

People show [a wolf in Blender in 3 min 22 s](https://www.mindstudio.ai/blog/skydive-creative-use-cases). Others report [mixed results, and half of a week's Pro limit used in 90 minutes](https://x.com/Stefan_3D_AI/status/2132965291277873291), or [silly errors and a second round for a cabin](https://damex.digital/blog/openai-skydive-review/). Two leading models [failed at 3D prints in opposite ways](https://www.xda-developers.com/asked-claude-gpt-design-3d-prints-failed-opposite-ways/). The reel with the phone cover itself was not found, so nothing is claimed about it.

Sizes used as a check: [iPhone 18 Pro, 150.0 × 71.9 × 8.75 mm](https://support.apple.com/148590); [rules for phone cases](https://eu.qidi3d.com/blogs/print-lab/tpu-phone-cases) (walls 1.5 to 2.5 mm, 0.2 to 0.5 mm of air).

## Not done yet

- Freely formed things (faces, animals, cloth). The shapes are boxes, cylinders, cones, balls, rings, outlines, turned shapes and letters.
- An AI that looks at the picture of the design and judges its beauty.
