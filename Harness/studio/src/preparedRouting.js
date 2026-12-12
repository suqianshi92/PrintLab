// Desktop permissions belong only to jobs explicitly using Studio.
export const needsStudioSenderSetup = items => Array.isArray(items) && items.some(item => item.transport === 'bambu_studio');
