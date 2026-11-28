import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { Router } from '@angular/router';
import { NgChartsModule } from 'ng2-charts';
import { ChartConfiguration, ChartData, ChartType } from 'chart.js';
import { forkJoin } from 'rxjs';
import { ApiService, PredictionRequest, PredictionResponse, BatchPredictionRequest, BatchPredictionResponse } from '../services/api.service';

@Component({
  selector: 'app-predict',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, NgChartsModule],
  template: `
    <div class="page-header">
      <h1 class="page-title">Date-Wise Predictions</h1>
      <p class="page-subtitle">Forecast gold/silver direction based on planetary positions and market features</p>
    </div>

    <!-- Single Prediction Form -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Single Date Prediction</h3>
      </div>
      <form [formGroup]="predictForm" (ngSubmit)="onPredict()" class="form-row">
        <div class="form-group">
          <label class="form-label">Date</label>
          <input type="date" class="form-control" formControlName="date" [max]="maxDate">
        </div>
        <div class="form-group">
          <label class="form-label">Metal</label>
          <select class="form-control form-select" formControlName="metal">
            <option value="gold">Gold</option>
            <option value="silver">Silver</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Horizon (days)</label>
          <select class="form-control form-select" formControlName="horizon_days">
            <option value="1">1 Day</option>
            <option value="5">5 Days (1 Week)</option>
            <option value="21">21 Days (1 Month)</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Feature Config</label>
          <select class="form-control form-select" formControlName="config">
            <option value="market_macro_planetary">Market + Macro + Planetary (Recommended)</option>
            <option value="market_only">Market Only</option>
            <option value="market_macro">Market + Macro</option>
            <option value="planetary_only">Planetary Only</option>
          </select>
        </div>
        <div class="form-group" style="align-self: flex-end;">
          <button type="submit" class="btn btn-gold btn-lg" [disabled]="predictForm.invalid || predicting">
            <span *ngIf="predicting" class="spinner" style="width:16px;height:16px;margin-right:8px;"></span>
            {{ predicting ? 'Predicting...' : 'Get Prediction' }}
          </button>
        </div>
      </form>
    </div>

    <!-- Batch Prediction -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Batch Prediction (Date Range)</h3>
      </div>
      <form [formGroup]="batchForm" (ngSubmit)="onBatchPredict()" class="form-row">
        <div class="form-group">
          <label class="form-label">Start Date</label>
          <input type="date" class="form-control" formControlName="startDate" [max]="maxDate">
        </div>
        <div class="form-group">
          <label class="form-label">End Date</label>
          <input type="date" class="form-control" formControlName="endDate" [max]="maxDate">
        </div>
        <div class="form-group">
          <label class="form-label">Metal</label>
          <select class="form-control form-select" formControlName="metal">
            <option value="gold">Gold</option>
            <option value="silver">Silver</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Horizon</label>
          <select class="form-control form-select" formControlName="horizon_days">
            <option value="1">1 Day</option>
            <option value="5">5 Days</option>
            <option value="21">21 Days</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Config</label>
          <select class="form-control form-select" formControlName="config">
            <option value="market_macro_planetary">Market + Macro + Planetary</option>
            <option value="planetary_only">Planetary Only</option>
          </select>
        </div>
        <div class="form-group" style="align-self: flex-end;">
          <button type="submit" class="btn btn-primary" [disabled]="batchForm.invalid || batchPredicting">
            {{ batchPredicting ? 'Running...' : 'Run Batch' }}
          </button>
        </div>
      </form>
    </div>

    <!-- Prediction Result -->
    <div class="card" *ngIf="prediction">
      <div class="card-header">
        <h3 class="card-title">Prediction Result</h3>
        <span class="badge" [ngClass]="{
          'badge-up': prediction.prediction === 1,
          'badge-down': prediction.prediction === -1,
          'badge-sideways': prediction.prediction === 0
        }">
          {{ prediction.prediction_label }}
        </span>
      </div>

      <div class="prediction-card">
        <div class="prediction-main">
          <div class="prediction-label" [ngClass]="{
            'up': prediction.prediction === 1,
            'down': prediction.prediction === -1,
            'sideways': prediction.prediction === 0
          }">
            {{ prediction.prediction_label }}
          </div>
          <div class="prediction-confidence">
            {{ prediction.metal | titlecase }} {{ prediction.horizon_days }}D Forecast for {{ prediction.date }}
          </div>

          <div class="prediction-probabilities">
            <div class="prob-item">
              <div class="prob-label">Down</div>
              <div class="prob-value down">{{ (prediction.probabilities['-1'] * 100) | number:'1.1-1' }}%</div>
            </div>
            <div class="prob-item">
              <div class="prob-label">Sideways</div>
              <div class="prob-value sideways">{{ (prediction.probabilities['0'] * 100) | number:'1.1-1' }}%</div>
            </div>
            <div class="prob-item">
              <div class="prob-label">Up</div>
              <div class="prob-value up">{{ (prediction.probabilities['1'] * 100) | number:'1.1-1' }}%</div>
            </div>
          </div>

          <div class="prediction-meta">
            <span>Config: {{ prediction.config }}</span>
            <span>Features: {{ getFeaturesUsed(prediction.model_info) }}</span>
            <span>Model: {{ getTrainedAt(prediction.model_info) ? (getTrainedAt(prediction.model_info) | date:'short') : 'Unknown' }}</span>
          </div>
        </div>

        <!-- Planetary Positions at Prediction Date -->
        <div style="margin-top: 24px; padding-top: 24px; border-top: 1px solid var(--border-color);">
          <h4 style="margin-bottom: 16px; color: var(--accent-gold);">Planetary Positions on {{ prediction.date }}</h4>
          <div class="planetary-grid">
            <div class="planet-card" *ngFor="let planet of getPlanetaryArray(prediction.planetary_positions)">
              <div class="planet-name">{{ planet.name }}</div>
              <div class="planet-lon">{{ planet.position.lon | number:'1.2-2' }}°</div>
              <div class="planet-sign">{{ planet.position.sign }}</div>
              <div class="planet-meta">
                <span class="planet-speed">{{ planet.position.speed > 0 ? '+' : '' }}{{ planet.position.speed | number:'1.4-4' }}°/day</span>
                <span class="badge badge-retro" *ngIf="planet.position.retro">Rx</span>
                <span *ngIf="planet.position.nakshatra !== undefined">Nak: {{ planet.position.nakshatra + 1 }}</span>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <!-- Batch Results Table -->
    <div class="card" *ngIf="batchResults && batchResults.length > 0">
      <div class="card-header">
        <h3 class="card-title">Batch Results ({{ batchResults.length }} predictions)</h3>
      </div>
      <div class="table-container">
        <table class="table">
          <thead>
            <tr>
              <th>Date</th>
              <th>Metal</th>
              <th>Horizon</th>
              <th>Prediction</th>
              <th>Probabilities</th>
              <th>Key Planetary</th>
            </tr>
          </thead>
          <tbody>
            <tr *ngFor="let p of batchResults">
              <td>{{ p.date }}</td>
              <td>{{ p.metal }}</td>
              <td>{{ p.horizon_days }}D</td>
              <td>
                <span class="badge" [ngClass]="{
                  'badge-up': p.prediction === 1,
                  'badge-down': p.prediction === -1,
                  'badge-sideways': p.prediction === 0
                }">
                  {{ p.prediction_label }}
                </span>
              </td>
              <td>
                <div style="display:flex;gap:8px;font-size:0.75rem;">
                  <span class="down">▼ {{ (p.probabilities['-1']*100)|number:'1.0-0' }}%</span>
                  <span class="sideways">◐ {{ (p.probabilities['0']*100)|number:'1.0-0' }}%</span>
                  <span class="up">▲ {{ (p.probabilities['1']*100)|number:'1.0-0' }}%</span>
                </div>
              </td>
              <td>
                <span *ngIf="getSunSign(p.planetary_positions)">{{ getSunSign(p.planetary_positions) }} ☉</span>
                <span *ngIf="getMoonSign(p.planetary_positions)"> ☽ {{ getMoonSign(p.planetary_positions) }}</span>
                <span class="badge badge-retro" *ngIf="isSaturnRetro(p.planetary_positions)">Saturn Rx</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>

      <!-- Batch Chart -->
      <div style="margin-top: 24px;">
        <h4 style="margin-bottom: 16px; color: var(--accent-gold);">Probability Distribution</h4>
        <canvas baseChart
                [data]="batchChartData"
                [options]="batchChartOptions"
                [type]="'bar'"
                height="300">
        </canvas>
      </div>
    </div>

    <!-- Errors -->
    <div class="alert alert-error" *ngIf="error">{{ error }}</div>
    <div class="alert alert-error" *ngIf="batchError">{{ batchError }}</div>
  `,
  styles: [``]
})
export class PredictComponent implements OnInit {
  predictForm: FormGroup;
  batchForm: FormGroup;

  prediction: PredictionResponse | null = null;
  batchResults: PredictionResponse[] = [];
  batchChartData: ChartData<'bar'> | undefined = undefined;

  predicting = false;
  batchPredicting = false;
  error = '';
  batchError = '';

  maxDate = new Date().toISOString().split('T')[0];

  chartOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: 'y',
    plugins: {
      legend: { display: false },
      tooltip: {
        backgroundColor: '#161b22',
        borderColor: '#30363d',
        borderWidth: 1,
        callbacks: {
          label: (ctx) => `${ctx.dataset.label}: ${ctx.raw}%`
        }
      }
    },
    scales: {
      x: {
        stacked: true,
        grid: { color: '#30363d' },
        ticks: { color: '#8b949e' }
      },
      y: {
        stacked: true,
        grid: { display: false },
        ticks: { color: '#e6edf3', font: { size: 11 } }
      }
    }
  };

  batchChartOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: { display: true, position: 'top', labels: { color: '#8b949e' } },
      tooltip: {
        backgroundColor: '#161b22',
        borderColor: '#30363d',
        borderWidth: 1
      }
    },
    scales: {
      x: { grid: { color: '#30363d' }, ticks: { color: '#8b949e' } },
      y: { grid: { display: false }, ticks: { color: '#e6edf3' } }
    }
  };

  constructor(
    private fb: FormBuilder,
    private api: ApiService,
    private router: Router
  ) {
    this.predictForm = this.fb.group({
      date: [this.maxDate, Validators.required],
      metal: ['gold', Validators.required],
      horizon_days: [5, Validators.required],
      config: ['market_macro_planetary', Validators.required]
    });

    this.batchForm = this.fb.group({
      startDate: [this.maxDate, Validators.required],
      endDate: [this.maxDate, Validators.required],
      metal: ['gold', Validators.required],
      horizon_days: [5, Validators.required],
      config: ['market_macro_planetary', Validators.required]
    });
  }

  ngOnInit() {
    // Set default end date to 7 days from start
    const start = new Date();
    const end = new Date(start);
    end.setDate(end.getDate() + 7);
    this.batchForm.patchValue({
      startDate: start.toISOString().split('T')[0],
      endDate: end.toISOString().split('T')[0]
    });
  }

  async onPredict() {
    if (this.predictForm.invalid) return;

    this.predicting = true;
    this.error = '';
    this.prediction = null;

    try {
      const request: PredictionRequest = this.predictForm.value;
      this.prediction = await this.api.predict(request).toPromise() as PredictionResponse;
    } catch (err: any) {
      this.error = err.message || 'Prediction failed';
    } finally {
      this.predicting = false;
    }
  }

  async onBatchPredict() {
    if (this.batchForm.invalid) return;

    const start = new Date(this.batchForm.value.startDate);
    const end = new Date(this.batchForm.value.endDate);
    if (start > end) {
      this.batchError = 'Start date must be before end date';
      return;
    }

    // Generate date range
    const dates: string[] = [];
    const current = new Date(start);
    while (current <= end) {
      dates.push(current.toISOString().split('T')[0]);
      current.setDate(current.getDate() + 1);
    }

    if (dates.length > 60) {
      this.batchError = 'Maximum 60 days allowed for batch prediction';
      return;
    }

    this.batchPredicting = true;
    this.batchError = '';
    this.batchResults = [];

    try {
      const request: BatchPredictionRequest = {
        dates,
        metal: this.batchForm.value.metal,
        horizon_days: this.batchForm.value.horizon_days,
        config: this.batchForm.value.config
      };

      const response = await this.api.predictBatch(request).toPromise() as BatchPredictionResponse;
      this.batchResults = response.predictions;
      this.updateBatchChart();
    } catch (err: any) {
      this.batchError = err.message || 'Batch prediction failed';
    } finally {
      this.batchPredicting = false;
    }
  }

  updateBatchChart() {
    if (!this.batchResults.length) return;

    const labels = this.batchResults.map(p => p.date);
    const upData = this.batchResults.map(p => (p.probabilities['1'] || 0) * 100);
    const sidewaysData = this.batchResults.map(p => (p.probabilities['0'] || 0) * 100);
    const downData = this.batchResults.map(p => (p.probabilities['-1'] || 0) * 100);

    this.batchChartData = {
      labels,
      datasets: [
        { label: 'Up', data: upData, backgroundColor: '#3fb950' },
        { label: 'Sideways', data: sidewaysData, backgroundColor: '#8b949e' },
        { label: 'Down', data: downData, backgroundColor: '#f85149' }
      ]
    };
  }

  getPlanetaryArray(positions: Record<string, any>): { name: string; position: any }[] {
    const order = ['sun', 'moon', 'mercury', 'venus', 'mars', 'jupiter', 'saturn', 'rahu', 'ketu'];
    return order
      .filter(k => positions[k])
      .map(name => ({ name, position: positions[name] }));
  }

  // Helper getters for template to avoid TypeScript index signature issues
  getSunSign(positions: Record<string, any>): string | undefined {
    return positions['sun']?.sign;
  }

  getMoonSign(positions: Record<string, any>): string | undefined {
    return positions['moon']?.sign;
  }

  isSaturnRetro(positions: Record<string, any>): boolean {
    return positions['saturn']?.retro ?? false;
  }

  getFeaturesUsed(modelInfo: Record<string, any> | undefined): string {
    if (!modelInfo) return 'N/A';
    return modelInfo['features_used'] ?? 'N/A';
  }

  getTrainedAt(modelInfo: Record<string, any> | undefined): string | undefined {
    if (!modelInfo) return undefined;
    return modelInfo['trained_at'];
  }
}