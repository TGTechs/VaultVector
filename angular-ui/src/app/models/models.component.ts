import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, Validators, ReactiveFormsModule } from '@angular/forms';
import { NgChartsModule } from 'ng2-charts';
import { ChartConfiguration, ChartData, ChartType } from 'chart.js';
import { ApiService, TrainRequest, TrainResponse } from '../services/api.service';

@Component({
  selector: 'app-models',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, NgChartsModule],
  template: `
    <div class="page-header">
      <h1 class="page-title">Model Training</h1>
      <p class="page-subtitle">Train LightGBM models for different feature configurations and horizons</p>
    </div>

    <!-- Training Form -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Train New Models</h3>
      </div>
      <form [formGroup]="trainForm" (ngSubmit)="onTrain()" class="form-row">
        <div class="form-group">
          <label class="form-label">Metal</label>
          <select class="form-control form-select" formControlName="metal">
            <option value="gold">Gold</option>
            <option value="silver">Silver</option>
          </select>
        </div>
        <div class="form-group">
          <label class="form-label">Horizons (days)</label>
          <div style="display: flex; gap: 12px;">
            <label style="display: flex; align-items: center; gap: 6px; cursor: pointer;">
              <input type="checkbox" [checked]="horizons.includes(1)" (change)="toggleHorizon(1)" class="form-check-input"> 1D
            </label>
            <label style="display: flex; align-items: center; gap: 6px; cursor: pointer;">
              <input type="checkbox" [checked]="horizons.includes(5)" (change)="toggleHorizon(5)" class="form-check-input"> 5D
            </label>
            <label style="display: flex; align-items: center; gap: 6px; cursor: pointer;">
              <input type="checkbox" [checked]="horizons.includes(21)" (change)="toggleHorizon(21)" class="form-check-input"> 21D
            </label>
          </div>
        </div>
        <div class="form-group">
          <label class="form-label">Walk-Forward Splits</label>
          <input type="number" class="form-control" formControlName="n_splits" min="3" max="20">
        </div>
        <div class="form-group">
          <label class="form-label">Min Training Days</label>
          <input type="number" class="form-control" formControlName="min_train_days" min="252" max="5000">
        </div>
        <div class="form-group">
          <label class="form-label">Embargo Gap (days)</label>
          <input type="number" class="form-control" formControlName="gap_days" min="0" max="63">
        </div>
        <div class="form-group" style="align-self: flex-end;">
          <button type="submit" class="btn btn-gold btn-lg" [disabled]="trainForm.invalid || training">
            <span *ngIf="training" class="spinner" style="width:16px;height:16px;margin-right:8px;"></span>
            {{ training ? 'Training...' : 'Start Training' }}
          </button>
        </div>
      </form>
    </div>

    <!-- Training Progress -->
    <div class="card" *ngIf="training">
      <div class="card-header">
        <h3 class="card-title">Training Progress</h3>
      </div>
      <div class="loading" style="padding: 48px;">
        <div class="spinner" style="width: 48px; height: 48px;"></div>
        <p style="margin-top: 16px; font-size: 1.125rem;">Training models for {{ trainForm.value.metal }}...</p>
        <p style="color: var(--text-muted); font-size: 0.875rem;">This may take several minutes. Please wait.</p>
      </div>
    </div>

    <!-- Training Results -->
    <div class="card" *ngIf="trainResult && !training">
      <div class="card-header">
        <h3 class="card-title">Training Results</h3>
        <span class="badge badge-success">Completed</span>
      </div>

      <div class="grid grid-3" style="margin-bottom: 24px;">
        <div class="stat-card">
          <div class="stat-label">Metal</div>
          <div class="stat-value gold">{{ trainResult.metal | titlecase }}</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Horizons Trained</div>
          <div class="stat-value">{{ trainResult.horizons.join(', ') }}D</div>
        </div>
        <div class="stat-card">
          <div class="stat-label">Status</div>
          <div class="stat-value up">{{ trainResult.status | titlecase }}</div>
        </div>
      </div>

      <!-- Results Table -->
      <div *ngFor="let horizonResult of getHorizonResults()">
        <h4 style="margin: 24px 0 12px; color: var(--accent-gold);">{{ horizonResult.horizon }}D Horizon</h4>
        <div class="table-container">
          <table class="table">
            <thead>
              <tr>
                <th>Config</th>
                <th>CV Accuracy</th>
                <th>Std Dev</th>
                <th>Majority Baseline</th>
                <th>Features</th>
              </tr>
            </thead>
            <tbody>
              <tr *ngFor="let config of horizonResult.configs">
                <td>{{ config.name }}</td>
                <td>
                  <span [class.up]="config.accuracy > 0.55" [class.down]="config.accuracy < 0.45">
                    {{ (config.accuracy * 100) | number:'1.2-2' }}%
                  </span>
                </td>
                <td>{{ (config.std * 100) | number:'1.2-2' }}%</td>
                <td>{{ (config.baseline * 100) | number:'1.1-1' }}%</td>
                <td>{{ config.features }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </div>

      <!-- Accuracy Chart -->
      <div style="margin-top: 24px;">
        <h4 style="margin-bottom: 16px; color: var(--accent-gold);">Cross-Validation Accuracy by Config</h4>
        <canvas baseChart
                [data]="accuracyChartData"
                [options]="accuracyChartOptions"
                [type]="'bar'"
                height="300">
        </canvas>
      </div>
    </div>

    <!-- Errors -->
    <div class="alert alert-error" *ngIf="error">{{ error }}</div>
  `,
  styles: [``]
})
export class ModelsComponent implements OnInit {
  trainForm: FormGroup;
  trainResult: TrainResponse | null = null;
  training = false;
  error = '';
  horizons = [1, 5, 21];

  accuracyChartData: ChartData<'bar'> | undefined = undefined;
  accuracyChartOptions: ChartConfiguration<'bar'>['options'] = {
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
      y: {
        grid: { color: '#30363d' },
        ticks: { color: '#8b949e', callback: (val) => `${val}%` },
        min: 0, max: 100
      }
    }
  };

  constructor(private fb: FormBuilder, private api: ApiService) {
    this.trainForm = this.fb.group({
      metal: ['gold', Validators.required],
      n_splits: [8, [Validators.required, Validators.min(3), Validators.max(20)]],
      min_train_days: [1260, [Validators.required, Validators.min(252)]],
      gap_days: [21, [Validators.required, Validators.min(0)]]
    });
  }

  ngOnInit() {}

  toggleHorizon(h: number) {
    const idx = this.horizons.indexOf(h);
    if (idx >= 0) {
      this.horizons.splice(idx, 1);
    } else {
      this.horizons.push(h);
      this.horizons.sort((a, b) => a - b);
    }
  }

  async onTrain() {
    if (this.trainForm.invalid || this.horizons.length === 0) return;

    this.training = true;
    this.error = '';
    this.trainResult = null;

    try {
      const request: TrainRequest = {
        ...this.trainForm.value,
        horizons: this.horizons
      };

      this.trainResult = await this.api.train(request).toPromise() as TrainResponse;
      this.updateAccuracyChart();
    } catch (err: any) {
      this.error = err.message || 'Training failed';
    } finally {
      this.training = false;
    }
  }

  getHorizonResults(): any[] {
    if (!this.trainResult?.results) return [];

    const results: any[] = [];
    for (const [key, value] of Object.entries(this.trainResult.results)) {
      const horizon = key.replace('horizon_', '').replace('d', '');
      const configs = Object.entries(value as any).map(([name, data]: [string, any]) => ({
        name,
        accuracy: data.cv_accuracy_mean,
        std: data.cv_accuracy_std,
        baseline: data.majority_baseline || 0,
        features: data.features?.length || 0
      }));
      results.push({ horizon: parseInt(horizon), configs });
    }
    return results.sort((a, b) => a.horizon - b.horizon);
  }

  updateAccuracyChart() {
    const horizonResults = this.getHorizonResults();
    if (!horizonResults.length) return;

    // Use the longest horizon for chart
    const latest = horizonResults[horizonResults.length - 1];
    const labels = latest.configs.map((c: any) => c.name.replace('_', ' '));
    const accuracies = latest.configs.map((c: any) => c.accuracy * 100);
    const baselines = latest.configs.map((c: any) => c.baseline * 100);

    this.accuracyChartData = {
      labels,
      datasets: [
        {
          label: 'Model Accuracy',
          data: accuracies,
          backgroundColor: accuracies.map((a: number) => a > 55 ? '#3fb950' : (a < 45 ? '#f85149' : '#8b949e')),
          borderColor: accuracies.map((a: number) => a > 55 ? '#5fd46f' : (a < 45 ? '#ff7b72' : '#a0a7b0')),
          borderWidth: 1
        },
        {
          label: 'Majority Baseline',
          data: baselines,
          backgroundColor: 'rgba(139, 148, 158, 0.3)',
          borderColor: '#8b949e',
          borderWidth: 1
          // borderDash not supported for bar charts in Chart.js
        }
      ]
    };
  }
}