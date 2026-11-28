import { Routes } from '@angular/router';

export const routes: Routes = [
  { path: '', redirectTo: '/dashboard', pathMatch: 'full' },
  {
    path: 'dashboard',
    loadComponent: () => import('./dashboard/dashboard.component').then(m => m.DashboardComponent)
  },
  {
    path: 'predict',
    loadComponent: () => import('./predict/predict.component').then(m => m.PredictComponent)
  },
  {
    path: 'planetary',
    loadComponent: () => import('./planetary/planetary.component').then(m => m.PlanetaryComponent)
  },
  {
    path: 'models',
    loadComponent: () => import('./models/models.component').then(m => m.ModelsComponent)
  },
  { path: '**', redirectTo: '/dashboard' }
];