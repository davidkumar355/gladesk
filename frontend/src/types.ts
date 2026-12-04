export type UserRole = 'OWNER' | 'STAFF';
export type PaymentMethod = 'CASH' | 'UPI' | 'CARD' | 'OTHER';
export type MembershipStatus = 'ACTIVE' | 'EXPIRING_SOON' | 'EXPIRED' | 'FROZEN';
export type MessagingChannel = 'link' | 'api';
export type RenewalMode = 'EXTEND_FROM_EXPIRY' | 'RESTART_FROM_PAYMENT_DATE';

export interface User {
  id: number;
  name: string;
  username: string;
  role: UserRole;
  is_active: boolean;
}

export interface Plan {
  id: number;
  name: string;
  duration_days: number;
  price: number;
  is_active: boolean;
}

export interface Membership {
  id: number;
  member_id: number;
  plan_id: number | null;
  plan_name: string;
  duration_days: number;
  start_date: string;
  end_date: string;
  amount_due: number;
  status_override: string | null;
  computed_status: MembershipStatus;
  days_delta: number;
  created_at: string;
}

export interface Payment {
  id: number;
  member_id: number;
  membership_id: number;
  amount_paid: number;
  method: PaymentMethod;
  paid_on: string;
  received_by: number;
  received_by_name: string | null;
  note: string;
}

export interface MemberSummary {
  id: number;
  user_code: number | null;
  full_name: string;
  phone: string;
  photo_path: string | null;
  whatsapp_opt_in: boolean;
  is_archived: boolean;
  current_membership: Membership | null;
}

export interface MemberReminderItem {
  id: number;
  reminder_type: string;
  channel: string;
  status: string;
  generated_on: string;
  sent_at: string | null;
  delivered_at: string | null;
  error_code: string | null;
  error_message: string | null;
  skip_reason: string | null;
}

export interface MemberDetail {
  id: number;
  user_code: number | null;
  full_name: string;
  phone: string;
  alternate_phone: string | null;
  gender: string | null;
  date_of_birth: string | null;
  joined_on: string;
  photo_path: string | null;
  notes: string;
  whatsapp_opt_in: boolean;
  whatsapp_opt_in_at: string | null;
  is_archived: boolean;
  created_at: string;
  updated_at: string;
  current_membership: Membership | null;
  memberships: Membership[];
  payments: Payment[];
  reminders: MemberReminderItem[];
}

export interface RenewPreview {
  member_id: number;
  plan_id: number;
  plan_name: string;
  duration_days: number;
  price: number;
  renewal_mode: RenewalMode;
  start_date: string;
  end_date: string;
}

export interface DashboardRow {
  member_id: number;
  user_code: number | null;
  full_name: string;
  phone: string;
  plan_name: string;
  end_date: string;
  days_delta: number;
  status: MembershipStatus;
}

export interface FailedBannerItem {
  reminder_id: number;
  member_name: string;
  error_code: string | null;
  error_message: string | null;
}

export interface DashboardData {
  active_count: number;
  expiring_5d_count: number;
  expired_count: number;
  collected_today: number;
  collected_month: number;
  pending_reminders_count: number;
  messaging_channel: MessagingChannel;
  failed_24h_count: number;
  failed_24h_errors: FailedBannerItem[];
  expiring_2d: DashboardRow[];
  expiring_5d: DashboardRow[];
  expired_pending: DashboardRow[];
}

export interface ReminderItem {
  id: number;
  member_id: number;
  member_name: string;
  member_user_code: number | null;
  member_phone: string;
  membership_id: number;
  plan_name: string;
  expiry_date: string;
  days_delta: number;
  reminder_type: string;
  channel: string;
  status: string;
  provider_message_id: string | null;
  attempts: number;
  error_code: string | null;
  error_message: string | null;
  generated_on: string;
  sent_at: string | null;
  delivered_at: string | null;
  skip_reason: string | null;
  message_preview: string;
  wa_url: string | null;
}

export interface RemindersListResponse {
  messaging_channel: MessagingChannel;
  counts: {
    pending: number;
    sent: number;
    failed: number;
    skipped: number;
  };
  items: ReminderItem[];
}

export interface ReportsData {
  month_label: string;
  total_collected: number;
  by_method: Record<string, number>;
  new_joins: number;
  renewals: number;
  lapses: number;
  retention_percent: number;
  last_month_expired_total: number;
  last_month_renewed_count: number;
  monthly_revenue: { month: string; label: string; total: number }[];
  messaging_channel: MessagingChannel;
  api_sent_this_month: number | null;
  api_delivery_rate: number | null;
}

export interface SettingsData {
  gym_name: string;
  gym_phone: string;
  grace_period_days: number;
  reminder_days_before: string;
  renewal_mode: RenewalMode;
  messaging_channel: MessagingChannel;
  whatsapp_templates: Record<string, string>;
  api_template_names: Record<string, string>;
  last_webhook_at: string | null;
  missing_whatsapp_env_vars: string[];
}

export interface ImportPreviewRow {
  row_number: number;
  name: string;
  phone: string;
  normalized_phone: string | null;
  user_code: number | null;
  plan: string;
  plan_id: number | null;
  start_date: string | null;
  end_date: string | null;
  amount_paid: number | null;
  valid: boolean;
  errors: string[];
}

export interface ImportPreviewResponse {
  total_rows: number;
  valid_count: number;
  invalid_count: number;
  rows: ImportPreviewRow[];
}
