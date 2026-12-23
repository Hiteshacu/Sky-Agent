"""Offline integration exercise. Chrome only gets local HTML. All input is confined to the test page.

Run with the project interpreter plus Playwright on sys.path and Chrome installed.
A screenshot is the only source of page content used by Sky. Browser DOM is used for test assertions.
"""
from __future__ import annotations

import io
import os
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from playwright.sync_api import sync_playwright

from skyagent import agent, config, inputs, choices
from skyagent.winapi import Rect
from tests.test_offline import FakeHost, observation

SPOKEN = ("So i want you to read the question okay find the answer and take the correct answer and you can "
          "object taking you can just see the next button click on the next button and you'll get one more questions "
          "so like that keep on going and complete all the 25 questions so this is my task")
# Question 2 is transcribed from the user's recording. The rest are local test examples.
PRACTICE = [
    ("Which planet is known as the Red Planet?", "Mars", "Venus", "Earth", "Jupiter"),
    ("Which of the following is similar to generalisation?", "Abstraction", "Computational thinking", "Decomposition", "Algorithm design"),
    ("Which is the largest ocean on Earth?", "Pacific", "Indian", "Atlantic", "Arctic"),
    ("What is the capital of France?", "Paris", "Rome", "Madrid", "Lisbon"),
    ("Which planet is closest to the Sun?", "Mercury", "Jupiter", "Venus", "Mars"),
    ("Which animal is a mammal?", "Dolphin", "Trout", "Salmon", "Shark"),
    ("Which gas is essential for human breathing?", "Oxygen", "Helium", "Hydrogen", "Neon"),
    ("What is the capital of Japan?", "Tokyo", "Beijing", "Seoul", "Osaka"),
    ("Which animal is the tallest?", "Giraffe", "Cat", "Dog", "Rabbit"),
    ("Which shape has three sides?", "Triangle", "Square", "Circle", "Pentagon"),
    ("Which is a programming language?", "Python", "Stone", "Wood", "Sand"),
    ("Which planet has the most prominent rings?", "Saturn", "Mercury", "Mars", "Venus"),
    ("Which is the largest continent?", "Asia", "Africa", "Europe", "Australia"),
    ("Which animal is a bird?", "Eagle", "Bear", "Goat", "Horse"),
    ("Which of these is a primary color of light?", "Red", "Black", "White", "Brown"),
    ("Which is the smallest prime number?", "Two", "Three", "Four", "Five"),
    ("What is the capital of Italy?", "Rome", "London", "Paris", "Berlin"),
    ("Which is the largest planet in our solar system?", "Jupiter", "Venus", "Earth", "Mercury"),
    ("Which country is home to the Great Wall?", "China", "Brazil", "Canada", "Spain"),
    ("Which organ pumps blood?", "Heart", "Liver", "Lung", "Stomach"),
    ("Which animal produces wool?", "Sheep", "Horse", "Elephant", "Cat"),
    ("Which of these is a metal?", "Iron", "Wood", "Rubber", "Glass"),
    ("Which of these is a web browser?", "Chrome", "Pencil", "Keyboard", "Notebook"),
    ("Which month comes after March?", "April", "January", "October", "May"),
    ("Which is the closest star to Earth?", "Sun", "Polaris", "Sirius", "Vega"),
]
HTML = """<!doctype html><meta charset="utf-8">
<style>
body {background:#f4f4fb;font:22px Arial;margin:60px}
main {background:white;border-radius:26px;padding:50px}
h2 {color:#6136bb;font-size:22px}
h1 {font-size:28px;margin:48px 0}
section {display:grid;grid-template-columns:1fr 1fr;gap:20px}
button {font:22px Arial;text-align:left;border-radius:16px;background:#f5f5fa;
border:1px solid #ddd;padding:25px}
button span {padding:10px 14px;margin-right:20px;color:#682bc4;font-weight:bold;background:#eee8ff}
button.picked {background:#c5f5d4}button.picked span {background:#168040;color:white}
footer {display:flex;justify-content:space-between;margin-top:60px}
footer button {background:#4632ae;color:white}footer button:disabled {opacity:.25}
</style><main></main>
<script>
let index = 0, historyLog = [], questions = [];
function show(){
 const [text,...options]=questions[index];
 document.querySelector('main').innerHTML='<h2>Question '+(index+1)+' of '+questions.length+'</h2><h1>'+text+'</h1><section></section><footer><button disabled>Previous</button><button id="next" disabled>'+(index+1===questions.length?'Submit':'Next')+'</button></footer>';
 const next = document.querySelector('#next');
 options.forEach((s,i)=>{
   let b=document.createElement('button');
   b.innerHTML='<span>'+String.fromCharCode(65+i)+'</span>'+s;
   b.onclick=()=>{historyLog.push([index,i]);b.classList.add('picked');next.disabled=false};
   document.querySelector('section').appendChild(b);
 });
 next.onclick=()=>{historyLog.push([index,next.innerText]);if(++index<questions.length)show()};
}
</script>"""


def main():
    total = int(sys.argv[1]) if len(sys.argv) > 1 else 25
    data = []
    for i, (prompt, *words) in enumerate(PRACTICE[:total]):
        offset = (i * 3 + 3) % 4
        data.append([prompt] + words[offset:] + words[:offset])
    exe = Path(os.environ["ProgramFiles"]) / "Google/Chrome/Application/chrome.exe"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=str(exe), headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 860}, offline=True)
        page.set_content(HTML)
        page.evaluate("q=>{questions=q;show()}", data)

        def see():
            o = observation()
            o.window_rect = Rect(0, 0, 1440, 860)
            o._screenshot = Image.open(io.BytesIO(page.screenshot()))
            return o

        def click(x, y, control):
            control.checkpoint()
            page.mouse.click(x, y)

        host = FakeHost()
        def uncertain(question):
            print("Paused", question)
            return None
        host.ask = uncertain
        a = agent.Agent(config.Settings(remember_talk=False), host)
        try:
            with patch.object(a, "_observe", side_effect=see), patch.object(a, "_focus_target"), \
                    patch.object(a, "_ensure_target"), patch.object(a, "_note_spot"), patch.object(a, "_log"), \
                    patch.object(inputs, "click", side_effect=click), patch.object(inputs, "release_modifiers"), \
                    patch.object(inputs, "press", side_effect=AssertionError), patch.object(inputs, "type_text", side_effect=AssertionError), \
                    patch.object(a, "_open_page", side_effect=AssertionError):
                read = a.run("Can you see the browser question?", inputs.Control(), spoken=True)
                print(read.summary, flush=True)
                assert read.success and not page.evaluate("historyLog.length")
                result = a.run(a.heard([SPOKEN]).text, inputs.Control(), spoken=True)
                log = page.evaluate("historyLog")
                print(result.summary, log)
                correct = sum(isinstance(k, int) and data[i][k+1] == PRACTICE[i][1] for i,k in log)
                print(f"{correct} correct, {len(log)} clicks, {total} questions")
                if not result.success:
                    o = see()
                    print(choices.read(o), [s for _, s in choices.ocr.lines(o.screenshot())])
                assert result.success and len(log) == total * 2 - 1
                assert all(i == j//2 and (k == "Next" if j%2 else isinstance(k, int)) for j,(i,k) in enumerate(log))
        finally:
            a.brain.stop()
            browser.close()


if __name__ == "__main__":
    main()
