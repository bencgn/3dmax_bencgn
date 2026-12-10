@echo off
python -c "import pymupdf" 2>nul
if errorlevel 1 (
    echo Installing PyMuPDF...
    python -m pip install PyMuPDF
)
python pdf_to_png.py
pause
