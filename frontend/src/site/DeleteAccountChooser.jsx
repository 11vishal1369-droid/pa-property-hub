import { Link } from "react-router-dom";
import { ArrowRight, Building2, KeyRound } from "lucide-react";

const OPTIONS = [
  { to: "/delete-owner-account", label: "Delete Owner Account", Icon: Building2, cls: "role-owner", id: "owner" },
  { to: "/delete-tenant-account", label: "Delete Tenant Account", Icon: KeyRound, cls: "role-tenant", id: "tenant" },
];

export default function DeleteAccountChooser() {
  return (
    <div data-testid="delete-account-chooser-page">
      <header className="legal-hero">
        <div className="site-wrap mx-auto max-w-2xl py-14">
          <p className="site-eyebrow site-eyebrow-light">Account</p>
          <h1 className="site-display hero-title mt-4 text-4xl sm:text-5xl" data-testid="delete-account-title">Delete Account</h1>
          <p className="mt-3 text-[#c9d6f5]">Choose the type of Propertys Available account you want to delete.</p>
        </div>
      </header>
      <div className="site-wrap py-12">
        <div className="legal-sheet mx-auto flex max-w-2xl flex-col gap-5">
          {OPTIONS.map(({ to, label, Icon, cls, id }) => (
            <Link key={id} to={to} className={`role-btn ${cls}`} data-testid={`delete-account-${id}-button`}>
              <span className="role-icon"><Icon className="h-7 w-7" strokeWidth={1.8} /></span>
              <span className="role-label">{label}</span>
              <ArrowRight className="role-arrow h-5 w-5" />
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
