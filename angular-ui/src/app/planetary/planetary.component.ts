import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormBuilder, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { NgChartsModule } from 'ng2-charts';
import { ChartConfiguration, ChartData, ChartType } from 'chart.js';
import { forkJoin } from 'rxjs';
import { ApiService, PlanetaryPosition, PlanetaryResponse } from '../services/api.service';

@Component({
  selector: 'app-planetary',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, NgChartsModule],
  template: `
    <div class="page-header">
      <h1 class="page-title">Planetary Positions</h1>
      <p class="page-subtitle">View planetary positions for any date with zodiac signs, nakshatras, and aspects</p>
    </div>

    <!-- Date Selector -->
    <div class="card">
      <div class="card-header">
        <h3 class="card-title">Select Date</h3>
      </div>
      <form [formGroup]="dateForm" class="date-range-picker">
        <div class="date-input-group">
          <label>Date:</label>
          <input type="date" class="form-control" formControlName="date" [max]="maxDate">
        </div>
        <div class="date-input-group">
          <label>Zodiac:</label>
          <select class="form-control form-select" formControlName="zodiac" style="width: auto;">
            <option value="sidereal">Sidereal (Lahiri)</option>
            <option value="tropical">Tropical</option>
          </select>
        </div>
        <div class="date-input-group">
          <label>Ayanamsa:</label>
          <select class="form-control form-select" formControlName="ayanamsa" style="width: auto;" *ngIf="dateForm.value.zodiac === 'sidereal'">
            <option value="lahiri">Lahiri</option>
            <option value="raman">Raman</option>
            <option value="krishnamurti">Krishnamurti</option>
          </select>
        </div>
        <button type="button" class="btn btn-gold" (click)="loadPlanetary()">Load Positions</button>
        <button type="button" class="btn btn-secondary" (click)="setToday()">Today</button>
      </form>
    </div>

    <!-- Current Positions -->
    <div class="card" *ngIf="planetaryData">
      <div class="card-header">
        <h3 class="card-title">Current Planetary Positions</h3>
        <div style="display: flex; gap: 12px; font-size: 0.75rem; color: var(--text-secondary);">
          <span>{{ planetaryData.sidereal ? 'Sidereal' : 'Tropical' }}</span>
          <span *ngIf="planetaryData.sidereal">• {{ planetaryData.ayanamsa | titlecase }}</span>
          <span>• {{ selectedDate }}</span>
        </div>
      </div>

      <div class="planetary-grid">
        <div class="planet-card" *ngFor="let planet of planetaryPlanets">
          <div class="planet-name">
            {{ getPlanetSymbol(planet.name) }} {{ planet.name | titlecase }}
          </div>
          <div class="planet-lon">{{ planet.position.lon | number:'1.2-2' }}°</div>
          <div class="planet-sign">{{ planet.position.sign }}</div>
          <div class="planet-meta">
            <span class="planet-speed">{{ planet.position.speed > 0 ? '+' : '' }}{{ planet.position.speed | number:'1.4-4' }}°/day</span>
            <span class="badge badge-retro" *ngIf="planet.position.retro">Rx</span>
            <span *ngIf="planet.position.nakshatra !== undefined">Nak: {{ planet.position.nakshatra + 1 }} ({{ getNakshatraName(planet.position.nakshatra) }})</span>
          </div>
        </div>
      </div>
    </div>

    <!-- Aspects Table -->
    <div class="card" *ngIf="planetaryData && aspects.length > 0">
      <div class="card-header">
        <h3 class="card-title">Major Aspects (Orb ≤ 6°)</h3>
      </div>
      <div class="table-container">
        <table class="table">
          <thead>
            <tr>
              <th>Planet A</th>
              <th>Aspect</th>
              <th>Planet B</th>
              <th>Orb</th>
              <th>Applying/Separating</th>
            </tr>
          </thead>
          <tbody>
            <tr *ngFor="let aspect of aspects">
              <td>{{ aspect.planetA | titlecase }}</td>
              <td>
                <span class="badge" [ngClass]="getAspectBadgeClass(aspect.type)">
                  {{ getAspectSymbol(aspect.type) }} {{ aspect.type | titlecase }}
                </span>
              </td>
              <td>{{ aspect.planetB | titlecase }}</td>
              <td>{{ aspect.orb | number:'1.2-2' }}°</td>
              <td>
                <span class="badge" [ngClass]="aspect.applying ? 'badge-up' : 'badge-down'">
                  {{ aspect.applying ? 'Applying' : 'Separating' }}
                </span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>

    <!-- Lunar Phase -->
    <div class="card" *ngIf="planetaryData">
      <div class="card-header">
        <h3 class="card-title">Lunar Phase</h3>
      </div>
      <div class="grid grid-3">
        <div class="stat-card" style="text-align: center;">
          <div class="stat-label">Phase Angle</div>
          <div class="stat-value gold">{{ lunarPhase | number:'1.2-2' }}°</div>
          <div class="stat-label">{{ getPhaseName(lunarPhase) }}</div>
        </div>
        <div class="stat-card" style="text-align: center;">
          <div class="stat-label">Moon Sign</div>
          <div class="stat-value">{{ moonPos?.sign }}</div>
          <div class="stat-label">Nakshatra: {{ getNakshatraName((moonPos?.nakshatra || 0)) }}</div>
        </div>
        <div class="stat-card" style="text-align: center;">
          <div class="stat-label">Sun Sign</div>
          <div class="stat-value">{{ sunPos?.sign }}</div>
          <div class="stat-label">Nakshatra: {{ getNakshatraName((sunPos?.nakshatra || 0)) }}</div>
        </div>
      </div>
    </div>

    <!-- Planetary Speed Chart -->
    <div class="card" *ngIf="planetaryData">
      <div class="card-header">
        <h3 class="card-title">Planetary Speeds</h3>
      </div>
      <canvas baseChart
              [data]="speedChartData"
              [options]="speedChartOptions"
              [type]="'bar'"
              height="300">
      </canvas>
    </div>

    <!-- Errors -->
    <div class="alert alert-error" *ngIf="error">{{ error }}</div>
    <div class="loading" *ngIf="loading">
      <div class="spinner"></div>
      <p>Loading planetary data...</p>
    </div>
  `,
  styles: [``]
})
export class PlanetaryComponent implements OnInit {
  dateForm: FormGroup;
  planetaryData: PlanetaryResponse | null = null;
  planetaryPlanets: { name: string; position: PlanetaryPosition }[] = [];
  aspects: any[] = [];
  lunarPhase = 0;
  selectedDate = '';
  loading = false;
  error = '';
  maxDate = new Date().toISOString().split('T')[0];

  // Chart
  speedChartData: ChartData<'bar'> | undefined = undefined;
  speedChartOptions: ChartConfiguration<'bar'>['options'] = {
    responsive: true,
    maintainAspectRatio: false,
    indexAxis: 'y',
    plugins: {
      legend: { display: false },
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

  private planetOrder = ['sun', 'moon', 'mercury', 'venus', 'mars', 'jupiter', 'saturn', 'rahu', 'ketu'];
  private planetSymbols: Record<string, string> = {
    sun: '☉', moon: '☽', mercury: '☿', venus: '♀', mars: '♂',
    jupiter: '♃', saturn: '♄', rahu: '☊', ketu: '☋'
  };

  private aspectSymbols: Record<string, string> = {
    conjunction: '☌', sextile: '⚹', square: '□', trine: '△', opposition: '☍'
  };

  private nakshatraNames = [
    'Ashwini', 'Bharani', 'Krittika', 'Rohini', 'Mrigashira', 'Ardra',
    'Punarvasu', 'Pushya', 'Ashlesha', 'Magha', 'Purva Phalguni', 'Uttara Phalguni',
    'Hasta', 'Chitra', 'Swati', 'Vishakha', 'Anuradha', 'Jyeshtha',
    'Mula', 'Purva Ashadha', 'Uttara Ashadha', 'Shravana', 'Dhanishta', 'Shatabhisha',
    'Purva Bhadrapada', 'Uttara Bhadrapada', 'Revati'
  ];

  private phaseNames = [
    { max: 45, name: 'New Moon 🌑' },
    { max: 90, name: 'Waxing Crescent 🌒' },
    { max: 135, name: 'First Quarter 🌓' },
    { max: 180, name: 'Waxing Gibbous 🌔' },
    { max: 225, name: 'Full Moon 🌕' },
    { max: 270, name: 'Waning Gibbous 🌖' },
    { max: 315, name: 'Last Quarter 🌗' },
    { max: 360, name: 'Waning Crescent 🌘' }
  ];

  constructor(private fb: FormBuilder, private api: ApiService) {
    this.dateForm = this.fb.group({
      date: [this.maxDate, Validators.required],
      zodiac: ['sidereal', Validators.required],
      ayanamsa: ['lahiri']
    });
  }

  ngOnInit() {
    this.loadPlanetary();
  }

  setToday() {
    this.dateForm.patchValue({ date: this.maxDate });
    this.loadPlanetary();
  }

  async loadPlanetary() {
    if (this.dateForm.invalid) return;

    this.loading = true;
    this.error = '';
    this.planetaryData = null;

    const { date, zodiac, ayanamsa } = this.dateForm.value;
    this.selectedDate = date;

    try {
      // Use the date-specific endpoint
      const response = await this.api.getPlanetaryForDate(date).toPromise() as PlanetaryResponse;
      this.planetaryData = response;
      this.processPlanetaryData();
    } catch (err: any) {
      this.error = err.message || 'Failed to load planetary data';
    } finally {
      this.loading = false;
    }
  }

  processPlanetaryData() {
    if (!this.planetaryData) return;

    // Order planets
    this.planetaryPlanets = this.planetOrder
      .filter(k => this.planetaryData!.positions[k])
      .map(name => ({ name, position: this.planetaryData!.positions[name] }));

    // Calculate lunar phase
    const moonPos = this.planetaryData.positions['moon'];
    const sunPos = this.planetaryData.positions['sun'];
    if (moonPos && sunPos) {
      this.lunarPhase = (moonPos.lon - sunPos.lon + 360) % 360;
    }

    // Calculate aspects
    this.calculateAspects();

    // Speed chart
    this.updateSpeedChart();
  }

  calculateAspects() {
    if (!this.planetaryData) return;

    const positions = this.planetaryData.positions;
    const aspects: any[] = [];
    const aspectAngles = { conjunction: 0, sextile: 60, square: 90, trine: 120, opposition: 180 };
    const orbLimit = 6;

    const bodies = Object.keys(positions);

    for (let i = 0; i < bodies.length; i++) {
      for (let j = i + 1; j < bodies.length; j++) {
        const a = bodies[i];
        const b = bodies[j];
        const lonA = positions[a].lon;
        const lonB = positions[b].lon;
        const speedA = positions[a].speed;
        const speedB = positions[b].speed;

        const separation = Math.abs(lonA - lonB) % 360;
        const angle = separation > 180 ? 360 - separation : separation;

        for (const [aspName, aspAngle] of Object.entries(aspectAngles)) {
          const orb = Math.abs(angle - aspAngle);
          if (orb <= orbLimit) {
            // Determine if applying or separating
            const relativeSpeed = speedA - speedB;
            const applying = (relativeSpeed > 0 && angle < aspAngle) || (relativeSpeed < 0 && angle > aspAngle);

            aspects.push({
              planetA: a,
              planetB: b,
              type: aspName,
              orb,
              applying
            });
          }
        }
      }
    }

    // Sort by orb (tightest first)
    this.aspects = aspects.sort((a, b) => a.orb - b.orb);
  }

  updateSpeedChart() {
    if (!this.planetaryData) return;

    const labels = this.planetaryPlanets.map(p => `${this.getPlanetSymbol(p.name)} ${p.name}`);
    const speeds = this.planetaryPlanets.map(p => p.position.speed);
    const retro = this.planetaryPlanets.map(p => p.position.retro);

    this.speedChartData = {
      labels,
      datasets: [{
        label: 'Speed (°/day)',
        data: speeds,
        backgroundColor: speeds.map((s, i) => retro[i] ? '#a371f7' : (s > 0 ? '#3fb950' : '#f85149')),
        borderColor: speeds.map((s, i) => retro[i] ? '#c084fc' : (s > 0 ? '#5fd46f' : '#ff7b72')),
        borderWidth: 1
      }]
    };
  }

  getPlanetSymbol(name: string): string {
    return this.planetSymbols[name.toLowerCase()] || '●';
  }

  getAspectSymbol(type: string): string {
    return this.aspectSymbols[type] || '';
  }

  getAspectBadgeClass(type: string): string {
    const classes: Record<string, string> = {
      conjunction: 'badge-warning',
      sextile: 'badge-up',
      square: 'badge-down',
      trine: 'badge-up',
      opposition: 'badge-warning'
    };
    return classes[type] || 'badge-warning';
  }

  getNakshatraName(index: number): string {
    return this.nakshatraNames[index % 27];
  }

  getPhaseName(angle: number): string {
    for (const phase of this.phaseNames) {
      if (angle <= phase.max) return phase.name;
    }
    return 'New Moon 🌑';
  }

  // Getters to avoid TypeScript index signature issues
  get moonPos(): PlanetaryPosition | undefined {
    return this.planetaryData?.positions['moon'];
  }

  get sunPos(): PlanetaryPosition | undefined {
    return this.planetaryData?.positions['sun'];
  }
}

import { Validators } from '@angular/forms';