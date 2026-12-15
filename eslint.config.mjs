import js from '@eslint/js';
import tseslint from 'typescript-eslint';
import react from 'eslint-plugin-react';
import reactHooks from 'eslint-plugin-react-hooks';

export default tseslint.config(
    {ignores: ['dash_deckgl_map/**', 'node_modules/**', '.venv/**']},
    js.configs.recommended,
    ...tseslint.configs.recommended,
    {
        files: ['src/**/*.{ts,tsx}', 'tests/unit_js/**/*.ts'],
        plugins: {react, 'react-hooks': reactHooks},
        settings: {react: {version: '18'}},
        rules: {
            ...react.configs.recommended.rules,
            'react-hooks/rules-of-hooks': 'error',
            'react/prop-types': 'off',
            '@typescript-eslint/no-explicit-any': 'error',
            '@typescript-eslint/no-non-null-assertion': 'off',
            'no-console': ['warn', {allow: ['warn', 'error']}],
        },
    }
);
