/**
 * Shared TypeScript Type Definitions
 */

export interface PublicRestaurantInfo {
  name: string;
  slug: string;
  description?: string;
  logo_url?: string;
  primary_color: string;
  secondary_color: string;
  google_review_url: string;
  contact_phone?: string;
  contact_email?: string;
  address?: string;
  is_active: boolean;
  subscription_status?: string;
}

export interface RestaurantAdminInfo extends PublicRestaurantInfo {
  id?: string;
  qr_destination_url: string;
  created_at?: string;
  updated_at?: string;
}

export interface RestaurantUpdatePayload {
  name?: string;
  description?: string;
  logo_url?: string;
  primary_color?: string;
  secondary_color?: string;
  google_review_url?: string;
  qr_destination_url?: string;
  contact_phone?: string;
  contact_email?: string;
  address?: string;
}

export interface QRScanResult {
  session_id: string;
  destination_url: string;
  subscription_status: 'active' | 'expired' | 'trial' | 'suspended';
  restaurant_name: string;
  restaurant_slug: string;
}

export interface QRDetails {
  slug: string;
  destination_url: string;
  qr_svg: string;
  qr_data_url: string;
  google_review_url?: string;
  is_direct_review_url?: boolean;
  is_maps_search_url?: boolean;
  review_url_status?: 'ready' | 'maps_search' | 'pending' | 'invalid';
}

export interface QRResolveResult {
  session_id: string;
  subscription_status: string;
  restaurant_name: string;
  restaurant_slug: string;
  redirect_url?: string | null;
  review_url_status: 'ready' | 'maps_search' | 'pending' | 'invalid' | 'blocked_subscription';
  tracked: boolean;
}

export interface FeedbackSubmissionPayload {
  session_id: string;
  food_rating: number; // 1-5
  service_rating: number; // 1-5
  ambience_rating: number; // 1-5
  overall_experience: 'positive' | 'neutral' | 'negative';
  positive_tags?: string[];
  improvement_tags?: string[];
  selected_prompts?: string[];
  customer_notes?: string;
}

export interface FeedbackPrompt {
  id: string;
  category: string;
  category_name: string;
  text: string;
  language: string;
  sentiment: 'positive' | 'neutral' | 'improvement';
  is_active: boolean;
}

export interface PromptCategory {
  key: string;
  name: string;
  count: number;
}

export interface FeedbackSubmissionResult {
  id?: string;
  session_id: string;
  overall_experience: string;
  created_at: string;
  google_review_prompt_eligible: boolean;
}

export interface MonthlyActivityItem {
  month: string; // YYYY-MM
  scans: number;
  feedbacks: number;
  review_clicks: number;
}

export interface AnalyticsSummary {
  total_scans: number;
  total_feedback_submissions: number;
  total_review_link_clicks: number;
  raw_scans: number;
}

export interface MonthlyActivityData {
  period: string;
  timezone: string;
  months: MonthlyActivityItem[];
}

export interface DashboardAnalytics {
  summary: AnalyticsSummary;
  monthly_activity: MonthlyActivityData;
  generated_at: string;
}

export interface AnalyticsOverview {
  total_qr_scans: number;
  total_feedback_submissions: number;
  google_review_link_clicks: number;
  monthly_activity: MonthlyActivityItem[];
  raw_qr_scans?: number;
}

export interface AdminUser {
  id?: string;
  username: string;
  full_name?: string;
  is_active: boolean;
}

export interface LoginResult {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface APIEnvelope<T> {
  success: boolean;
  message: string;
  data: T;
}

export type SubscriptionLifecycleStatus = 'active' | 'inactive' | 'expired' | 'cancelled';

export interface SubscriptionStatus {
  status: SubscriptionLifecycleStatus;
  plan_id: string;
  plan_name: string;
  amount_paise: number;
  amount_display: string;
  currency: string;
  billing_interval: string;
  started_at?: string | null;
  current_period_start?: string | null;
  current_period_end?: string | null;
  expires_at: string;
  remaining_days: number;
  is_expired: boolean;
  can_renew: boolean;
  payment_reference?: string | null;
  notes?: string | null;
  updated_by?: string | null;
  action?: string | null;
  updated_at?: string | null;
}

export interface ManualSubscriptionActivatePayload {
  started_at?: string;
  expires_at?: string;
  months?: number;
  payment_reference?: string;
  notes?: string;
}

export interface ManualSubscriptionExtendPayload {
  months?: number;
  expires_at?: string;
  payment_reference?: string;
  notes?: string;
}

export interface ManualSubscriptionDeactivatePayload {
  status: 'inactive' | 'cancelled';
  notes?: string;
}

export interface ManualSubscriptionUpdatePayload {
  status: SubscriptionLifecycleStatus;
  started_at?: string;
  expires_at?: string;
  payment_reference?: string;
  notes?: string;
}

export interface ManualSubscriptionActionResult {
  subscription: SubscriptionStatus;
  message: string;
}

export interface SubscriptionHistoryItem {
  id?: string | null;
  status: string;
  action?: string | null;
  amount_paise: number;
  amount_display: string;
  currency: string;
  started_at?: string | null;
  current_period_start?: string | null;
  current_period_end?: string | null;
  expires_at: string;
  payment_reference?: string | null;
  notes?: string | null;
  updated_by?: string | null;
  created_at: string;
}

export interface SubscriptionHistoryResult {
  records: SubscriptionHistoryItem[];
  total: number;
}
