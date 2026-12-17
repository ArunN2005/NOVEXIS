# NOVEXIS in-cab dashboard

Tablet dashboard for the NOVEXIS carry-back system (Tata Technologies InnoVent-27). It opens with the boot animation, then the in-cab display; swipe or use the dock to move between pages.

`index.html` has everything embedded (truck renders, fonts, scene), so it works offline. `assets/` holds the Tata logo files it loads.

## Running it

- Easiest: double-click `index.html` to open it in Chrome or Edge.
- Or, on Windows, double-click `start-server.bat` and open http://localhost:8080/. On Mac/Linux, run `python3 -m http.server 8080` in this folder.

For the presentation, open it full screen (F11) on a tablet-sized window.
