import { StaffShell } from "./shell";

export default function StaffAppLayout({ children }: { children: React.ReactNode }) {
  return <StaffShell>{children}</StaffShell>;
}
