import { Component } from '@angular/core';
import { RouterOutlet, RouterLink, RouterLinkActive } from '@angular/router';
import { CommonModule } from '@angular/common';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, RouterOutlet, RouterLink, RouterLinkActive],
  template: `
    <div class="app-layout">
      <header class="header">
        <a routerLink="/" class="header-brand" aria-label="VaultVector Home">
          <div class="header-logo">V</div>
          <span class="header-title">VaultVector</span>
        </a>

        <nav class="header-nav" aria-label="Main navigation">
          <a routerLink="/dashboard" routerLinkActive="active" class="nav-link">Dashboard</a>
          <a routerLink="/predict" routerLinkActive="active" class="nav-link">Predictions</a>
          <a routerLink="/planetary" routerLinkActive="active" class="nav-link">Planetary</a>
          <a routerLink="/models" routerLinkActive="active" class="nav-link">Models</a>
        </nav>

        <div class="header-status">
          <span class="status-indicator" [class.running]="apiStatus === 'ok'" [class.stopped]="apiStatus !== 'ok'"></span>
          <span>{{ apiStatus === 'ok' ? 'API Connected' : 'API Disconnected' }}</span>
        </div>
      </header>

      <main class="main-content" role="main">
        <router-outlet></router-outlet>
      </main>

      <footer class="footer">
        <p>VaultVector - Research tool only. Not financial advice. Forecasts are probabilistic.</p>
      </footer>
    </div>
  `,
  styles: [``]
})
export class AppComponent {
  apiStatus = 'checking';

  constructor() {
    this.checkApiStatus();
    setInterval(() => this.checkApiStatus(), 30000);
  }

  async checkApiStatus() {
    try {
      const response = await fetch('http://127.0.0.1:8000/health');
      const data = await response.json();
      this.apiStatus = data.status === 'ok' ? 'ok' : 'error';
    } catch {
      this.apiStatus = 'error';
    }
  }
}