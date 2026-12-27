import {defineConfig} from 'vite';
import react from '@vitejs/plugin-react';
import {resolve} from 'node:path';
export default defineConfig({plugins:[react()],publicDir:false,define:{'process.env.NODE_ENV':JSON.stringify('production')},build:{outDir:'dist-v2-scene',emptyOutDir:true,lib:{entry:resolve(__dirname,'src/v2-scene.tsx'),formats:['es'],fileName:()=> 'scene.js'}}});
