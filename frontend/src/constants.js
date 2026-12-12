export const ROLE_TITLES = ["POD_LEAD", "SENIOR_EXEC", "EXEC", "FLOATER"];
export const WEEKLY_OFF_TYPES = ["FIXED", "ROTATIONAL_1", "ROTATIONAL_2"];
export const SHIFT_TYPES = ["GENERAL", "MORNING", "EVENING", "NIGHT"];
export const RESOURCE_MODELS = ["SINGLE_RESOURCE", "MULTI_RESOURCE"];
export const OPERATING_RULES = [
  "365_DAYS",
  "DAILY_EX_HOLIDAYS",
  "MON_SAT_EX_HOLIDAYS",
  "MON_FRI_EX_HOLIDAYS",
  "CUSTOM_DAYS",
];
export const PROCESS_SHIFT_TYPES = ["GENERAL", "MORNING", "EVENING", "NIGHT", "CUSTOM"];
export const ASSIGNMENT_ROLES = ["PRIMARY", "SECONDARY", "SHARED"];
export const TIME_OFF_TYPES = ["PLANNED_LEAVE", "COMP_OFF", "EMERGENCY_UNAVAILABLE"];
export const TIME_OFF_STATUSES = ["APPROVED", "PENDING", "CANCELLED"];
export const WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"];
export const ROSTER_LEVELS = [
  { id: "company", label: "Company" },
  { id: "pod", label: "Pod" },
  { id: "brand", label: "Brand" },
  { id: "process", label: "Process" },
  { id: "employee", label: "Employee" },
];
export const CONFLICT_TYPES = [
  "UNCOVERED_PROCESS",
  "UNDERSTAFFED",
  "LEAVE_CONFLICT",
  "WEEKLY_OFF_CONFLICT",
  "FIXED_WEEKLY_OFF_VIOLATED",
  "INSUFFICIENT_WEEKLY_OFFS",
  "EXCESS_WEEKLY_OFFS",
  "INCOMPATIBLE_SHIFT",
  "INSUFFICIENT_REST",
  "OVER_CAPACITY",
  "UNASSIGNED_ELIGIBILITY",
  "MULTI_BRAND_GAP",
  "CONSECUTIVE_DAYS_EXCEEDED",
  "PREFERENCE_VIOLATED",
];
