# NOVEXIS Dump Rush

## At the stall

1. Extract the ZIP if needed. The host computer needs Node.js 24. The tablet only needs a modern WebGL 2 browser.
2. Connect the host and tablet to the same private Wi-Fi or laptop hotspot. Double-click **Start Dump Rush.cmd** on Windows, or run **node server.js** from this folder. Keep the host awake. All assets are local.
3. On the host, use http://localhost:3177. On the tablet, enter the URL printed for the host Wi-Fi adapter. Run **ipconfig** to match the Wi-Fi IPv4 address if several addresses appear. Recheck after changing networks. If the venue isolates devices, use your own hotspot. Windows may prompt for private network access.
4. Select full screen where supported. Landscape orientation is recommended. Keep the tablet awake using its display settings.

## Visitor flow

Choose a truck bed, start the game, and optionally enter a public nickname. Tap to start the 15-second clock. Repeated taps raise the front of the bed, tipping dirt out the back. Stopping lets the bed return. The space bar also works. There is a single load. The attempt ends when the truck empties or the timer expires. Each percent unloaded earns 100 points, with an extra 250 points per second left for finishing early. Sustaining roughly 6.5 taps per second can clear the standard bed. The lined bed needs about 4.5 taps per second.

Drag across the truck to orbit, pinch or scroll to zoom, and tap Reset view to restore the initial camera. Camera controls work before and during play.

The results compare identical taps on both beds. Only the played mode is logged. The lower release threshold and higher flow rate illustrate reduced carry-back. Scores and thresholds are game settings, not engineering measurements. The screen returns home after 90 seconds on results.

## Leaderboard and storage

The leaderboard combines every device using this host. It refreshes every five seconds and shows the top 50 plus the current run. Select a mode to rank only its attempts. Scores, public nicknames, modes, taps and UTC timestamps persist in scores.sqlite on the host. During a connection loss an open game queues submissions in browser storage where available. Reconnect and open the leaderboard to retry.

Use a trusted event network. Scores come from the game client. This build has no account verification or competition anti-cheat. For a fresh event, stop the server and rename scores.sqlite to a backup before restarting. For practice, open a separate PowerShell window in this folder and run the following commands.

    $env:DB_FILE = 'practice.sqlite'
    $env:PORT = '3180'
    node server.js

Open http://localhost:3180 for practice.


## Development

From the repository root, run `cd game` and `npm start` with Node.js 24. The game uses bundled browser assets and built-in Node modules. For the automated browser test, install Chrome, run `npm ci`, then `npm test`. The test uses an in-memory database on port 3181.

The optimized truck meshes and textures are included in `public/`. The optional `optimize.mjs` script needs a local copy of the original Hitachi GLB in this directory to regenerate them. Run `node quarry.mjs` to regenerate the backdrop.
