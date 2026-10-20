/** Example job descriptions offered on first run and in the Create screen. */
export interface ExampleJob {
  id: string;
  title: string;
  description: string;
}

export const EXAMPLE_JOBS: ExampleJob[] = [
  {
    id: "bookkeeper",
    title: "Small-business bookkeeper",
    description:
      "Bookkeeper for a 12-person landscaping company. Reconcile the business checking and credit card accounts every month, categorise transactions, chase missing receipts, prepare month-end profit and loss and balance sheet reports, and flag anything that needs the accountant's attention before quarterly tax filings.",
  },
  {
    id: "food-safety",
    title: "Restaurant food-safety lead",
    description:
      "Food-safety lead for a 60-seat restaurant. Maintain HACCP logs, run daily temperature checks for cold and hot holding, train new line cooks on allergen handling and cross-contamination, prepare for health inspections, and write corrective actions when a check fails.",
  },
  {
    id: "it-support",
    title: "IT support for a small office",
    description:
      "IT support generalist for a 25-person office using Microsoft 365. Onboard and offboard staff accounts, enforce multi-factor authentication, troubleshoot Wi-Fi and printer issues, keep laptops patched, document procedures, and recognise phishing attempts so they can be reported quickly.",
  },
  {
    id: "grant-writer",
    title: "Nonprofit grant writer",
    description:
      "Grant writer for a community literacy nonprofit. Find foundation and government grant opportunities that fit the mission, draft letters of inquiry and full proposals, build program budgets and logic models, track deadlines and reporting requirements, and keep a library of reusable boilerplate.",
  },
];

export function exampleById(id: string | null): ExampleJob | undefined {
  return EXAMPLE_JOBS.find((e) => e.id === id);
}
