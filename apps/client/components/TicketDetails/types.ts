export interface TicketUser {
  id?: string;
  name?: string;
  email?: string;
  image?: string;
  external_user?: boolean;
  isAdmin?: boolean;
}

export interface TicketComment {
  id: string;
  text?: string;
  createdAt: string;
  user?: TicketUser | null;
  userId?: string;
  replyEmail?: string;
}

export interface TicketFile {
  id: string;
  filename: string;
  mime?: string;
  size?: number;
  createdAt: string;
  user?: TicketUser | null;
  url: string;
}

/** Fields the details view reads; the API may return more. */
export interface TicketDetail {
  id: string;
  Number?: number;
  title: string;
  detail?: string | null;
  type?: string;
  priority?: string;
  isComplete?: boolean;
  hidden?: boolean;
  locked?: boolean;
  fromImap?: boolean;
  createdAt?: string;
  createdBy?: TicketUser | null;
  assignedTo?: TicketUser | null;
  client?: { name?: string } | null;
  businessUnit?: { name?: string } | null;
  following?: string[];
  comments?: TicketComment[];
  [extra: string]: unknown;
}

export interface PickerOption {
  id: string;
  name: string;
  value?: string;
}

export interface PreviewAttachment {
  url: string;
  filename?: string;
  mime?: string;
  size?: number;
  kind: "image" | "video";
}
