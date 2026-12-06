WattWise
Georgia Tech CSE 6242 | Team 024

DESCRIPTION

WattWise asks which household routines contribute most to the evening
electricity peak from 5 to 8 p.m. UK time. We used meter readings from the
IDEAL Household Energy Dataset and grouped 33,905 household-days into five
routines based on when electricity was used during the day.

The dashboard shows each routine's daily pattern and compares its share
of all-day use with its share of evening use. You can look at individual
homes to see appliance power and room temperatures, compare results across
clustering settings, and explore how rooftop solar and a battery might
change evening demand from the grid.

IDEAL dataset: https://doi.org/10.7488/ds/2836

INSTALLATION

The quickest way to try WattWise is to open the hosted demo:
https://wattwise-taupe-seven.vercel.app/

To run it locally, you need Git, Python 3, and a modern browser. The page
loads D3 and Leaflet over the internet. Clone the project to get the
prepared data and keep the repository's folder structure intact:

    git clone --depth 1 https://github.com/ishan-jawale/wattwise.git
    cd wattwise

The prepared data are enough to run the dashboard. To reproduce the
analysis from the raw readings, see the setup and data download steps
in README.md and wattwise/README.md in the repository.

EXECUTION

From the repository root, start the local server:

    python3 -m http.server 8767 --bind 127.0.0.1

Leave the terminal running and open this address in your browser:

    http://localhost:8767/wattwise/clustering/visualizations/index.html

Start with the peak leverage chart. The early-evening routine accounts
for about 21% of all-day electricity use and 34% of use from 5 to 8 p.m.
Click its row to jump to the appliance explorer. Pick a home, use
Previous or Next to move between matching days, and drag across the
overview timeline to zoom in on the power and temperature charts.

Press Ctrl+C in the terminal to stop the server.
