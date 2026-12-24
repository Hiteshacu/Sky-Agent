---
name: Table, chart or document
words: csv, spreadsheet, table, chart, graph, report, excel, json, document, invoice, list of
tools: python, pandoc, soffice
---
- Take facts only from the TASK and the SCREEN given with it. What is not there stays empty; never make a number up.
- Tables as .csv with a line of headings; Excel opens it. Charts as .svg written by a Python script, with title, units and names of the axes.
- Then a small Python script reads the file again and checks the number of rows, the sums, and that nothing is missing.
