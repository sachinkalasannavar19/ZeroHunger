# Surplus Food Connect (UN SDG 2: Zero Hunger)

Surplus Food Connect is a web application built with Python and Django to connect food donors (hotels, wedding halls, hostel messes, and restaurants) with nearby verified NGOs so surplus food is rescued and served instead of wasted.

## Tech Stack
- **Backend:** Python, Django 6.0.x
- **Database:** MySQL 8.0 (via PyMySQL) with a SQLite fallback option
- **Frontend:** Django HTML Templates, Bootstrap 5, Bootstrap Icons, plain JavaScript
- **Maps & Charts (upcoming phases):** Leaflet + OpenStreetMap, Chart.js

## Local Setup (Windows PowerShell)
1. Create and activate the virtual environment:
   ```powershell
   python -m venv venv
   .\venv\Scripts\Activate.ps1
   ```
2. Install dependencies:
   ```powershell
   pip install -r requirements.txt
   ```
3. Copy `.env.example` to `.env` and fill in your `SECRET_KEY`, MySQL password, and `DEMO_PASSWORD`.
4. Run the development server:
   ```powershell
   python manage.py runserver
   ```
