"use client";

import { ArrowRight, LoaderCircle } from "lucide-react";
import { motion } from "motion/react";
import { useRouter, useSearchParams } from "next/navigation";
import { type FormEvent, useEffect, useState } from "react";

import { Field } from "@/components/form/field";
import { Brand, BrandLogo } from "@/components/shell/brand";
import { ThemeSwitch } from "@/components/shell/theme-switch";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useAuthState, useLogin, useSetupOwner } from "@/lib/api/queries";
import { ease } from "@/lib/motion";

const STEPS = [
  { n: "01", title: "Describe the job", body: "Paste a job description in plain English." },
  { n: "02", title: "It studies", body: "Public manuals, standards and guides — every claim cited." },
  { n: "03", title: "Ready for duty", body: "Work is checked against sources before you see it." },
];

function safeNext(value: string | null): string {
  return value && value.startsWith("/") && !value.startsWith("//") ? value : "/";
}

export function LoginScreen() {
  const router = useRouter();
  const params = useSearchParams();
  const auth = useAuthState();
  const login = useLogin();
  const setup = useSetupOwner();
  const setupMode = auth.data?.needs_setup ?? params.get("mode") === "setup";
  const next = safeNext(params.get("next"));

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (auth.data?.user) router.replace(next);
  }, [auth.data?.user, next, router]);

  const pending = login.isPending || setup.isPending;
  const passwordTooShort = setupMode && password.length > 0 && password.length < 12;

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    const options = { onError: (e: Error) => setError(e.message) };
    if (setupMode) setup.mutate({ email, password, display_name: displayName }, options);
    else login.mutate({ email, password }, options);
  };

  return (
    <div className="grid min-h-dvh lg:grid-cols-[1.1fr_1fr]">
      {/* Brand stage: always the dark Precision Matrix, whatever the theme — the artwork is made for it. */}
      <section className="dark matrix relative hidden flex-col justify-between overflow-hidden border-r bg-background p-12 text-foreground lg:flex">
        <motion.div
          initial={{ opacity: 0, y: 12, filter: "blur(6px)" }}
          animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
          transition={{ duration: 0.9, ease: ease.outExpo }}
          className="flex flex-col items-start"
        >
          <BrandLogo width={400} className="-ml-4 drop-shadow-[0_0_36px_rgb(139_92_246/0.22)]" />
        </motion.div>
        <div className="max-w-lg">
          <h2 className="display mt-10 text-[2.4rem]">
            Describe a job.
            <br />
            <span className="metallic">Get an agent</span> that did its homework.
          </h2>
          <ol className="mt-10 grid gap-px overflow-hidden rounded-xl border bg-border">
            {STEPS.map((step, i) => (
              <motion.li
                key={step.n}
                initial={{ opacity: 0, x: -12 }}
                animate={{ opacity: 1, x: 0 }}
                transition={{ delay: 0.15 + i * 0.09, duration: 0.5, ease: ease.outExpo }}
                className="flex gap-5 bg-card p-5"
              >
                <span className="font-mono text-xs text-signal-ink">{step.n}</span>
                <span>
                  <span className="block font-medium">{step.title}</span>
                  <span className="text-sm text-muted-foreground">{step.body}</span>
                </span>
              </motion.li>
            ))}
          </ol>
        </div>
        <p className="font-mono text-[11px] text-muted-foreground">
          Lawful public sources only · robots.txt respected · every claim traceable
        </p>
      </section>

      <section className="relative flex flex-col px-6 py-8 sm:px-12">
        <div className="flex items-center justify-between">
          <span className="lg:invisible">
            <Brand />
          </span>
          <ThemeSwitch />
        </div>
        <div className="mx-auto flex w-full max-w-sm flex-1 flex-col justify-center py-12">
          <motion.div
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.5, ease: ease.outExpo }}
          >
            <p className="eyebrow mb-3">{setupMode ? "First run" : "Welcome back"}</p>
            <h1 className="display text-4xl font-medium">{setupMode ? "Set up the console" : "Sign in"}</h1>
            <p className="mt-2 text-sm text-muted-foreground">
              {setupMode
                ? "Create the owner account. You can link Telegram and add provider keys afterwards."
                : "Use the owner account for this Agent Factory."}
            </p>

            <form onSubmit={submit} className="mt-8 flex flex-col gap-4" noValidate>
              {setupMode && (
                <Field label="Your name">
                  {(ids) => (
                    <Input
                      {...ids}
                      autoComplete="name"
                      required
                      value={displayName}
                      onChange={(e) => setDisplayName(e.target.value)}
                    />
                  )}
                </Field>
              )}
              <Field label="Email">
                {(ids) => (
                  <Input
                    {...ids}
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                  />
                )}
              </Field>
              <Field
                label="Password"
                hint={setupMode ? "At least 12 characters. A passphrase works well." : undefined}
                error={passwordTooShort ? "Use at least 12 characters." : null}
              >
                {(ids) => (
                  <Input
                    {...ids}
                    type="password"
                    autoComplete={setupMode ? "new-password" : "current-password"}
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                  />
                )}
              </Field>

              {error && (
                <p role="alert" className="tint-contradicted rounded-lg px-3 py-2 text-sm">
                  {error}
                </p>
              )}

              <Button
                type="submit"
                size="lg"
                className="mt-2 h-10"
                disabled={pending || !email || !password || passwordTooShort || (setupMode && !displayName)}
              >
                {pending && <LoaderCircle className="animate-spin" />}
                {setupMode ? "Create owner account" : "Sign in"}
                {!pending && <ArrowRight data-icon="inline-end" />}
              </Button>
            </form>
          </motion.div>
        </div>
      </section>
    </div>
  );
}
