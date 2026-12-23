import type { Experiment } from "@/api/queries";

const TWO_MINUTES = 120;

function formatSeconds(from: string, to: string): string {
  const seconds = Math.max(1, Math.round((Date.parse(to) - Date.parse(from)) / 1000));
  if (seconds >= TWO_MINUTES) {
    return `${Math.round(seconds / 60)} minutes`;
  }
  return seconds === 1 ? "one second" : `${seconds} seconds`;
}

const AS_IT_SHOULD = "which is how it should be";

const count = (events: number) => (events === 1 ? "One event" : `${events} events`);

function describeResend({ handled, sent }: Experiment): string {
  return handled < sent
    ? `The last event is on its way again. ${handled} of ${sent} arrived.`
    : `The last event arrived ${sent} more times and nothing changed, ${AS_IT_SHOULD}.`;
}

function describeShuffle({ changed, handled, sent }: Experiment): string {
  if (handled < sent) {
    return `${count(sent)} in a random order. ${handled} of ${sent} arrived.`;
  }
  const arrived = `${count(sent)} arrived again in a random order`;
  if (changed === 0) {
    return `${arrived} and everything is still the same, ${AS_IT_SHOULD}.`;
  }
  const news = changed === 1 ? "One of them" : `${changed} of them`;
  return `${arrived}. ${news} changed something, because Stripe had news in the meantime.`;
}

function describeCrash({ crashed_at, handled_at }: Experiment): string {
  if (!crashed_at) {
    return "An event from Stripe is on its way. The server stops when it arrives.";
  }
  const stopped = "The server stopped in the middle of an event, before anything was saved.";
  if (!handled_at) {
    return `${stopped} It tries again after 10 seconds.`;
  }
  const later = formatSeconds(crashed_at, handled_at);
  return `${stopped} The next try finished it ${later} later, so nothing got lost.`;
}

const DESCRIBE = { crash: describeCrash, resend: describeResend, shuffle: describeShuffle };

export const describeExperiment = (experiment: Experiment): string =>
  DESCRIBE[experiment.kind](experiment);
