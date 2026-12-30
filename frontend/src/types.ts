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
  must_change_password?: boolean;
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
  created_by: number;
  created_by_name?: string | null;
  event_type: string;
  edited_at?: string | null;
  edited_by?: number | null;
  note?: string;
  is_voided?: boolean;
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
  is_voided?: boolean;
}

export interface MemberSummary {
  id: number;
  user_code: number | null;
  full_name: string;
  phone: string | null;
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
  phone: string | null;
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
  history: HistoryEntry[];
}

export interface RenewPreview {
  member_id: number;
  plan_id: number | null;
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
  phone: string | null;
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
  member_phone: string | null;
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

export interface ReportsByStaffRow {
  user_id: number;
  name: string;
  is_active: boolean;
  events: number;
  new_members: number;
  renewals: number;
  total_collected: number;
  by_method: Record<string, number>;
}

export interface ReportsData {
  month_label: string;
  start_date: string;
  end_date: string;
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
  by_staff: ReportsByStaffRow[];
}

export type EventType = 'NEW_JOIN' | 'RENEWAL';

export interface HistoryEntry {
  id: number;
  member_id: number;
  member_name: string;
  member_phone: string | null;
  member_user_code: number | null;
  member_is_archived: boolean;
  event_type: EventType;
  plan_id: number | null;
  plan_name: string;
  duration_days: number;
  start_date: string;
  end_date: string;
  amount_paid: number;
  method: PaymentMethod;
  note: string;
  created_at: string;
  created_by: number;
  created_by_name: string;
  created_by_is_active: boolean;
  edited_at: string | null;
  edited_by: number | null;
  edited_by_name: string | null;
  is_voided: boolean;
  voided_at: string | null;
  voided_by_name: string | null;
  void_reason: string | null;
}

export interface HistoryPerUser {
  user_id: number;
  name: string;
  is_active: boolean;
  events: number;
  amount_collected: number;
}

export interface HistoryListResponse {
  start_date: string;
  end_date: string;
  items: HistoryEntry[];
  summary: {
    total_events: number;
    new_members: number;
    renewals: number;
    total_collected: number;
    per_user: HistoryPerUser[];
  };
  staff_options: { id: number; name: string; is_active: boolean }[];
}

export interface HistoryEditTrailItem {
  id: number;
  action: string;
  timestamp: string;
  editor_id: number | null;
  editor_name: string;
  reason: string;
  before: Record<string, unknown>;
  after: Record<string, unknown>;
  end_date_overridden: boolean;
}

export interface HistoryEntryDetail {
  entry: HistoryEntry;
  can_edit: boolean;
  edit_disabled_reason: string | null;
  can_void: boolean;
  latest_edit_reason: string | null;
  edit_trail: HistoryEditTrailItem[];
}

export interface HistoryFieldDiff {
  field: string;
  label: string;
  before: string;
  after: string;
}

export interface HistoryEditPreview {
  computed_end_date: string;
  final_end_date: string;
  end_date_overridden: boolean;
  resulting_member_status: string;
  pending_reminders_to_skip: number;
  changes: HistoryFieldDiff[];
  effect_summary: string;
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

export type AdmsDateFormat = 'ISO_DATETIME' | 'COMPACT_DATE';
export type AdmsBlockMode = 'BOTH' | 'DISABLE_FLAG' | 'DATE_EXPIRY';

export interface BiometricDevice {
  id: number;
  name: string;
  serial_number: string;
  is_active: boolean;
  is_online: boolean;
  last_seen_at: string | null;
  firmware_info: string | null;
  highest_device_pin: number;
  auto_sync_enabled: boolean;
  block_expired_enabled: boolean;
  honor_grace_period: boolean;
  adms_date_format: AdmsDateFormat;
  adms_block_mode: AdmsBlockMode;
  sync_interval_sec: number;
  default_finger_id: number;
  enroll_retry_count: number;
  relay_secret_configured: boolean;
}

export interface BiometricIdentity {
  id: number;
  device_id: number;
  member_id: number | null;
  member_name: string | null;
  device_pin: number;
  device_name: string;
  privilege: number;
  has_fingerprint: boolean;
  finger_count: number;
  access_status: string;
  valid_from: string | null;
  valid_until: string | null;
  last_synced_at: string | null;
  sync_error: string | null;
  updated_at: string;
}

export interface BiometricCommand {
  id: number;
  device_id: number;
  member_id: number | null;
  member_name: string | null;
  command_type: string;
  payload_text: string;
  status: string;
  attempts: number;
  created_at: string;
  sent_at: string | null;
  acked_at: string | null;
  result_code: string | null;
  error_message: string | null;
}

export interface AttendanceLog {
  id: number;
  device_id: number;
  member_id: number | null;
  member_name: string | null;
  member_user_code: number | null;
  device_pin: number;
  checked_in_at: string;
  verify_mode: string;
  verify_status: string;
}

export interface BiometricRawLog {
  id: number;
  device_sn: string;
  method: string;
  path: string;
  query_string: string;
  body_preview: string;
  response_preview: string;
  created_at: string;
}

export interface BiometricStatus {
  device_configured: boolean;
  device_online: boolean;
  device_name: string | null;
  serial_number: string | null;
  last_seen_at: string | null;
  pending_commands: number;
  failed_commands: number;
  unlinked_users: number;
  today_checkins: number;
}

export interface BiometricMemberSummary {
  device_configured: boolean;
  device_online: boolean;
  identity: BiometricIdentity | null;
  recent_checkins: AttendanceLog[];
}
