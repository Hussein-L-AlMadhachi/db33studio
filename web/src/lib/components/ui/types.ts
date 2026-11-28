export type ButtonVariant = 'default' | 'primary' | 'ghost' | 'danger';
export type ButtonSize = 'sm' | 'md' | 'lg';
export type BadgeTone = 'pk' | 'fk' | 'accent' | 'muted' | 'ok' | 'warn' | 'bad';

export interface SelectOption {
  value: string;
  label: string;
  /** Optional hover hint, used to advertise a keyboard shortcut. */
  title?: string;
}
