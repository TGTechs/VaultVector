import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable, throwError } from 'rxjs';
import { catchError, map } from 'rxjs/operators';

export interface PlanetaryPosition {
  lon: number;
  speed: number;
  retro: boolean;
  sign?: string;
  nakshatra?: number;
}

export interface PlanetaryResponse {
  sidereal: boolean;
  ayanamsa: string;
  positions: Record<string, PlanetaryPosition>;
}

export interface PredictionRequest {
  date: string;
  metal: 'gold' | 'silver';
  horizon_days: number;
  config: string;
}

export interface PredictionResponse {
  date: string;
  metal: string;
  horizon_days: number;
  config: string;
  prediction: number;
  prediction_label: string;
  probabilities: Record<string, number>;
  planetary_positions: Record<string, PlanetaryPosition>;
  model_info: Record<string, any>;
  disclaimer: string;
}

export interface BatchPredictionRequest {
  dates: string[];
  metal: 'gold' | 'silver';
  horizon_days: number;
  config: string;
}

export interface BatchPredictionResponse {
  predictions: PredictionResponse[];
  disclaimer: string;
}

export interface TrainRequest {
  metal: 'gold' | 'silver';
  horizons: number[];
  n_splits: number;
  min_train_days: number;
  gap_days: number;
}

export interface TrainResponse {
  status: string;
  metal: string;
  horizons: number[];
  results: any;
  disclaimer: string;
}

export interface HealthResponse {
  status: string;
  version: string;
}

@Injectable({
  providedIn: 'root'
})
export class ApiService {
  private baseUrl = 'http://127.0.0.1:8000';

  constructor(private http: HttpClient) {}

  // Health
  health(): Observable<HealthResponse> {
    return this.http.get<HealthResponse>(`${this.baseUrl}/health`).pipe(
      catchError(this.handleError)
    );
  }

  // Planetary
  getPlanetaryNow(): Observable<PlanetaryResponse> {
    return this.http.get<PlanetaryResponse>(`${this.baseUrl}/planetary/now`).pipe(
      catchError(this.handleError)
    );
  }

  getPlanetaryForDate(date: string): Observable<PlanetaryResponse> {
    return this.http.get<PlanetaryResponse>(`${this.baseUrl}/planetary/${date}`).pipe(
      catchError(this.handleError)
    );
  }

  // Predictions
  predict(request: PredictionRequest): Observable<PredictionResponse> {
    return this.http.post<PredictionResponse>(`${this.baseUrl}/predict`, request).pipe(
      catchError(this.handleError)
    );
  }

  predictBatch(request: BatchPredictionRequest): Observable<BatchPredictionResponse> {
    return this.http.post<BatchPredictionResponse>(`${this.baseUrl}/predict/batch`, request).pipe(
      catchError(this.handleError)
    );
  }

  // Training
  train(request: TrainRequest): Observable<TrainResponse> {
    return this.http.post<TrainResponse>(`${this.baseUrl}/train`, request).pipe(
      catchError(this.handleError)
    );
  }

  // Legacy
  forecast(metal: string, horizonDays: number = 5): Observable<any> {
    return this.http.get(`${this.baseUrl}/forecast/${metal}`, {
      params: new HttpParams().set('horizon_days', horizonDays)
    }).pipe(catchError(this.handleError));
  }

  private handleError(error: any) {
    console.error('API Error:', error);
    let message = 'An error occurred';
    if (error.error?.detail) {
      message = error.error.detail;
    } else if (error.message) {
      message = error.message;
    }
    return throwError(() => new Error(message));
  }
}