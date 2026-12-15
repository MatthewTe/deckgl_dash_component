import {defineConfig} from 'vitest/config';

export default defineConfig({
    test: {
        include: ['tests/unit_js/**/*.test.ts'],
        environment: 'node',
    },
});
