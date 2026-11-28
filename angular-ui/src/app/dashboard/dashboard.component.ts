import { Component, OnInit, OnDestroy } from '@angular/core';
import { CommonModule } from '@angular/common';
import { NgChartsModule } from 'ng2-charts';
import { ChartConfiguration, ChartData, ChartType } from 'chart.js';
import { Subject, takeUntil, forkJoin } from 'rxjs';
import { ApiService, PlanetaryPosition, HealthResponse } from '../services/api.service';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule, NgChartsModule],
  template: `
    <div class="page-header">
      <h1 class="page-title">Dashboard</h1>
      <p class="page-subtitle">Overview of metals, planetary positions, and system status</p>
    </div>

    <div class="alert alert-info" *ngIf="!apiConnected">
      <strong>API Disconnected</strong> - Please ensure the FastAPI server is running on port 8000
    </div>

    <!-- Stats Row -->
    <div class="grid grid-4">
      <div class="stat-card">
        <div class="stat-label">Gold Price</div>
        <div class="stat-value gold">{{ goldPrice | number:'1.2-2' }}</div>
        <div class="stat-change" [class.positive]="goldChange > 0" [class.negative]="goldChange < 0">
          {{ goldChange > 0 ? '+' : '' }}{{ goldChange | number:'1.2-2' }}%
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Silver Price</div>
        <div class="stat-value">{{ silverPrice | number:'1.2-2' }}</div>
        <div class="stat-change" [class.positive]="silverChange > 0" [class.negative]="silverChange < 0">
          {{ silverChange > 0 ? '+' : '' }}{{ silverChange | number:'1.2-2' }}%
        </div>
      </div>
      <div class="stat-card">
        <div class="stat-label">Gold/Silver Ratio</div>
        <div class="stat-value">{{ gsr | number:'1.2-2' }}</div>
      </div>
      <div class="stat-card">
        <div class="stat-label">API Status</div>
        <div class="stat-value" [class.up]="apiConnected" [class.down]="!apiConnected">
          {{ apiConnected ? 'Connected' : 'Disconnected' }}
        </div>
      </div>
    </div>

    <!-- Charts Row -->
    <div class="grid grid-2">
      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Price Chart</h3>
        </div>
        <div class="card-body" *ngIf="chartData">
          <canvas baseChart
                  [data]="chartData"
                  [options]="chartOptions"
                  [type]="'line'">
          </canvas>
        </div>
        <div class="loading" *ngIf="!chartData && !error">
          <div class="spinner"></div>
          <p>Loading price data...</p>
        </div>
      </div>

      <div class="card">
        <div class="card-header">
          <h3 class="card-title">Current Planetary Positions</h3>
        </div>
        <div class="planetary-grid" *ngIf="planetaryData">
          <div class="planet-card" *ngFor="let planet of planetaryPlanets">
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
        <div class="loading" *ngIf="!planetaryData && !planetaryError">
          <div class="spinner"></div>
          <p>Loading planetary data...</p>
        </div>
        <div class="alert alert-warning" *ngIf="planetaryError">
          {{ planetaryError }}
        </div>
      </div>
    </div>

    <!-- Quick Actions -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Quick Actions</h3>
      </div>
      <div class="btn-group">
        <button class="btn btn-gold" routerLink="/predict">
          Make Prediction
        </button>
        <button class="btn btn-primary" routerLink="/planetary">
          View Planetary Calendar
        </button>
        <button class="btn btn-secondary" routerLink="/models">
          Manage Models
        </button>
        <button class="btn btn-secondary" (click)="refreshData()">
          Refresh Data
        </button>
      </div>
    </div>
  `,
  styles: [``]
})
export class DashboardComponent implements OnInit, OnDestroy {
  private destroy$ = new Subject<void>();

  // Data
  goldPrice = 0;
  silverPrice = 0;
  goldChange = 0;
  silverChange = 0;
  gsr = 0;
  apiConnected = false;

  planetaryData: Record<string, PlanetaryPosition> | null = null;
  planetaryError = '';
  planetaryPlanets: { name: string; position: PlanetaryPosition }[] = [];

  // Chart
  chartData: ChartData<'line'> | null | undefined = null;
  chartOptions: ChartConfiguration<'line'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    plugins: {
      legend: {
        display: true,
        position: 'top',
        labels: { color: '#8b949e', font: { size: 12 } }
      },
      tooltip: {
        backgroundColor: '#161b22',
        borderColor: '#30363d',
        borderWidth: 1,
        padding: 12,
        titleColor: '#e6edf3',
        bodyColor: '#e6edf3'
      }
    },
    scales: {
      x: {
        grid: { color: '#30363d' },
        ticks: { color: '#8b949e' }
      },
      y: {
        grid: { color: '#30363d' },
        ticks: { color: '#8b949e' }
      }
    },
    interaction: { mode: 'index', intersect: false }
  };

  error = '';

  constructor(private api: ApiService) {}

  ngOnInit() {
    this.loadDashboardData();
  }

  ngOnDestroy() {
    this.destroy$.next();
    this.destroy$.complete();
  }

  loadDashboardData() {
    forkJoin({
      health: this.api.health(),
      planetary: this.api.getPlanetaryNow()
    }).pipe(takeUntil(this.destroy$)).subscribe({
      next: ({ health, planetary }) => {
        this.apiConnected = health.status === 'ok';
        this.planetaryData = planetary.positions;
        this.planetaryPlanets = Object.entries(planetary.positions).map(([name, pos]) => ({
          name, position: pos
        }));
        this.loadPriceData();
      },
      error: (err) => {
        this.apiConnected = false;
        this.planetaryError = err.message || 'Failed to load planetary data';
        this.loadPriceData(); // Still try to load prices from local data
      }
    });
  }

  loadPriceData() {
    // Try to load from local parquet via API or fallback to mock data
    // In production, you'd have an endpoint for this
    this.generateMockPriceData();
  }

  generateMockPriceData() {
    // Mock data for demo - replace with actual API call when available
    const days = 60;
    const labels = Array.from({ length: days }, (_, i) => {
      const d = new Date();
      d.setDate(d.getDate() - days + i);
      return d.toISOString().split('T')[0];
    });

    let gold = 2000;
    let silver = 25;
    const goldData = [];
    const silverData = [];

    for (let i = 0; i < days; i++) {
      gold += (Math.random() - 0.48) * 10;
      silver += (Math.random() - 0.5) * 0.3;
      goldData.push(Math.max(gold, 1500));
      silverData.push(Math.max(silver, 15));
    }

    this.goldPrice = goldData[goldData.length - 1];
    this.silverPrice = silverData[silverData.length - 1];
    this.goldChange = ((goldData[goldData.length - 1] - goldData[goldData.length - 2]) / goldData[goldData.length - 2]) * 100;
    this.silverChange = ((silverData[silverData.length - 1] - silverData[silverData.length - 2]) / silverData[silverData.length - 2]) * 100;
    this.gsr = this.goldPrice / this.silverPrice;

    this.chartData = {
      labels,
      datasets: [
        {
          label: 'Gold (USD)',
          data: goldData,
          borderColor: '#d4a843',
          backgroundColor: 'rgba(212, 168, 67, 0.1)',
          tension: 0.3,
          fill: true,
          pointRadius: 0,
          pointHoverRadius: 4,
          yAxisID: 'y'
        },
        {
          label: 'Silver (USD)',
          data: silverData,
          borderColor: '#b8c0cc',
          backgroundColor: 'rgba(184, 192, 204, 0.1)',
          tension: 0.3,
          fill: true,
          pointRadius: 0,
          pointHoverRadius: 4,
          yAxisID: 'y1'
        }
      ]
    };
  }

  refreshData() {
    this.loadDashboardData();
  }
}