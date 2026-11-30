
import typescript from '@rollup/plugin-typescript'

export default {
    input: 'src/app.ts',
    output: {
        file: 'dist/app.js',
        format: 'esm',
    },
    onwarn: (warning, defaultHandler) => {
        if (warning.code === 'UNRESOLVED_IMPORT') return
        defaultHandler(warning)
    },
    plugins: [
        typescript({
            tsconfig: './tsconfig.json',
        }),
    ],
}
