import { validateEntity } from "./entityHandlers.js";
import { getOptionalHandler, resolveHandlers } from "./handlerRegistry.js";

/**
 * @typedef {import("@openai/chatkit").Command} Command
 * @typedef {import("@openai/chatkit").CommandSelection} CommandSelection
 * @typedef {import("@openai/chatkit").CommandsOption} CommandsOption
 */

/** @returns {Command} */
function validateCommand(command, context) {
  if (!command || typeof command !== "object" || Array.isArray(command)) {
    throw new Error(`${context} must be an object.`);
  }

  for (const key of ["id", "label"]) {
    if (typeof command[key] !== "string" || !command[key].trim()) {
      throw new Error(`${context} must include a non-empty string '${key}'.`);
    }
  }

  const result = { id: command.id, label: command.label };
  for (const key of ["description", "icon", "group"]) {
    if (command[key] != null) {
      if (typeof command[key] !== "string") {
        throw new Error(`${context} field '${key}' must be a string when provided.`);
      }
      result[key] = command[key];
    }
  }

  return result;
}

function validateCommands(commands, context) {
  if (!Array.isArray(commands)) {
    throw new Error(`${context} must be an array of commands.`);
  }

  return commands.map((command, index) => validateCommand(command, `${context} at index ${index}`));
}

/** @returns {CommandSelection | void} */
function validateSelection(selection) {
  if (selection === undefined) {
    return;
  }

  if (selection?.type === "entity") {
    return { type: "entity", entity: validateEntity(selection.entity, "ChatKit command entity") };
  }

  if (selection?.type === "menu") {
    return { type: "menu", commands: validateCommands(selection.commands, "ChatKit command menu") };
  }

  throw new Error("ChatKit command onSelect must return an entity selection, a menu, or nothing.");
}

/** @returns {CommandsOption | undefined} */
export function buildCommandsOption(globalScope, lookupPath, config) {
  if (!lookupPath && config == null) {
    return undefined;
  }

  const option = { enabled: config == null ? true : config.enabled };
  if (typeof option.enabled !== "boolean") {
    throw new Error("ChatKit commands 'enabled' must be a boolean.");
  }

  if (lookupPath) {
    const handlers = resolveHandlers(globalScope, lookupPath, "command");
    const onSearch = getOptionalHandler(handlers, lookupPath, "onSearch", "command");
    const onSelect = getOptionalHandler(handlers, lookupPath, "onSelect", "command");

    if (onSearch) {
      option.onSearch = async (query) =>
        validateCommands(await onSearch(query), "ChatKit command search results");
    }
    if (onSelect) {
      option.onSelect = async (command) =>
        validateSelection(await onSelect(validateCommand(command, "ChatKit selected command")));
    }
  }

  return option;
}
