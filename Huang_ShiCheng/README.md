# Kubernetes-Grade Comparative Autoscaler Simulation

[![Python Simulation CI](https://github.com/ShiChengH05/CSc59866_Group5/actions/workflows/ci-Huang.yml/badge.svg)](https://github.com/ShiChengH05/CSc59866_Group5/actions/workflows/ci-Huang.yml)

## Overview
This project executes, validates, and documents a Kubernetes-grade comparative autoscaler simulation using real Alibaba trace data (`MSResource_0.csv`). It benchmarks three scaling strategies across 30-second operational cycles:
1. **Reactive HPA (Baseline):** Modeled with 6-cycle (3-minute) pod startup lags and scale-down cooldown stabilization windows.
2. **Point Prediction:** Proactive machine learning forecasting using a `RandomForestRegressor` (60-second / 2-cycle horizon).
3. **Interval Prediction:** Proactive uncertainty-bounded forecasting incorporating tree variance safety margins to absorb traffic spikes.

---

## Setup & Execution Steps
1. Download the required dataset (`MSResource_0.csv`) from this public Google Drive link: [https://drive.google.com/file/d/1HCEoGIfoUEIhCztWZRJ1oVlz5YE3PJyG/view?usp=drive_link] using your cuny/ccny email. 
2. Open [Google Colab](https://colab.research.google.com/).
3. Upload `autoscaler_simulation.ipynb` from the `Huang_ShiCheng` directory.
4. When prompted by the first cell, upload the downloaded `MSResource_0.csv` file.
5. Select **Runtime > Run all** to execute the simulation and generate the comparative metrics report.

---

## Expected Outcome
Successful execution produces a detailed comparative performance table evaluating across 3 strategies:
* **Average Over-Provisioning (%)**
* **SLO Violations (Count)**
* **Root Mean Square Error (RMSE) & Mean Absolute Error (MAE)** for prediction (forecast) only.
* **Shortfall Magnitude & Duration** (measured in 30-second cycles)
* **Resource Cost Ceiling Constraint Check** (ensuring Interval Prediction stays within a $\le 10\%$ cost increase over Point Prediction).
